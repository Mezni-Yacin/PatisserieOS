"""Fidélité : LoyaltyProgram, LoyaltyAccount, LoyaltyTransaction."""

from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
)
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


# FIX: bornes pour les points (évite les valeurs aberrantes).
MAX_POINTS = 2_147_483_647  # IntegerField max

# FIX: signe attendu par type de transaction.
INBOUND_TX = {"earn", "adjust"}
OUTBOUND_TX = {"redeem", "expire"}


# ---------------------------------------------------------------------------
# LoyaltyProgram
# ---------------------------------------------------------------------------
class LoyaltyProgram(TenantAwareModel):
    """Règles du programme de fidélité propres à chaque pâtisserie."""

    name = models.JSONField(default=dict)
    points_per_tnd = models.DecimalField(
        _("Points gagnés par 1.000 TND dépensé"),
        max_digits=8,
        decimal_places=2,
        default=Decimal("10.00"),
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("999999.99")),
        ],
    )
    tnd_per_point = models.DecimalField(
        _("Valeur en TND de 1 point"),
        max_digits=12,
        decimal_places=4,
        default=Decimal("0.0100"),
        validators=[
            MinValueValidator(Decimal("0.0001")),
            MaxValueValidator(Decimal("99999999.9999")),
        ],
    )
    min_redeem_points = models.PositiveIntegerField(
        default=100,
        validators=[MinValueValidator(1)],
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "loyalty_program"
        verbose_name = _("Programme de fidélité")
        verbose_name_plural = _("Programmes de fidélité")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant"],
                name="unique_loyalty_prog_per_tenant",
            ),
        ]

    def __str__(self) -> str:
        if isinstance(self.name, dict):
            label = (
                self.name.get("fr")
                or self.name.get("ar")
                or self.name.get("en")
            )
        else:
            label = str(self.name) if self.name else None
        return label or f"LoyaltyProgram ({self.tenant_id})"

    def clean(self):
        super().clean()

        # FIX: name : au moins une langue.
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom du programme doit contenir au moins une langue.")}
            )

        # FIX: points_per_tnd > 0 et tnd_per_point > 0 (déjà par validateurs,
        # mais on garde un check explicite pour les appels directs).
        if self.points_per_tnd is not None and self.points_per_tnd <= 0:
            raise ValidationError(
                {"points_per_tnd": _("Le taux doit être strictement positif.")}
            )
        if self.tnd_per_point is not None and self.tnd_per_point <= 0:
            raise ValidationError(
                {"tnd_per_point": _("La valeur du point doit être strictement positive.")}
            )

    def save(self, *args, **kwargs):
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# LoyaltyAccount
# ---------------------------------------------------------------------------
class LoyaltyAccount(TenantAwareModel):
    """Compte de points de fidélité d'un client au sein d'un tenant."""

    class Tier(models.TextChoices):
        BRONZE = "bronze", _("Bronze")
        SILVER = "silver", _("Argent")
        GOLD = "gold", _("Or")
        VIP = "vip", _("VIP")

    customer = models.OneToOneField(
        "customers.Customer",
        on_delete=models.CASCADE,
        related_name="loyalty_account",
    )
    # FIX: solde de points >= 0 (jamais négatif).
    points_balance = models.IntegerField(
        default=0,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(MAX_POINTS),
        ],
    )
    # FIX: lifetime_points >= 0 (déjà via PositiveIntegerField).
    lifetime_points = models.PositiveIntegerField(
        default=0,
        validators=[MaxValueValidator(MAX_POINTS)],
    )
    tier = models.CharField(
        max_length=20,
        choices=Tier.choices,
        default=Tier.BRONZE,
        db_index=True,
    )

    class Meta:
        db_table = "loyalty_account"
        verbose_name = _("Compte de fidélité")
        verbose_name_plural = _("Comptes de fidélité")
        ordering = ["-created_at"]
        constraints = [
            # FIX: 1 compte par (tenant, customer) — redondant avec OneToOne
            # mais explicite pour la sémantique multi-tenant.
            models.UniqueConstraint(
                fields=["tenant", "customer"],
                name="unique_loyalty_account_per_tenant_customer",
            ),
            # FIX: points_balance >= 0 côté DB.
            models.CheckConstraint(
                check=Q(points_balance__gte=0),
                name="loyalty_account_balance_non_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "tier"]),
        ]

    def __str__(self) -> str:
        return f"{self.customer_id} — {self.points_balance} pts ({self.tier})"

    def clean(self):
        super().clean()

        # FIX: cohérence customer ↔ tenant.
        if self.customer_id and self.tenant_id:
            try:
                cust_tenant_id = self.customer.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"customer": _("Le client n'existe pas.")}
                )
            if cust_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"customer": _("Le client appartient à un autre tenant.")}
                )

        # FIX: points_balance non négatif (redondant avec le validateur,
        # mais message plus clair).
        if self.points_balance is not None and self.points_balance < 0:
            raise ValidationError(
                {"points_balance": _("Le solde de points ne peut pas être négatif.")}
            )

    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/client AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.customer_id:
            self.tenant_id = self.customer.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# LoyaltyTransaction
# ---------------------------------------------------------------------------
class LoyaltyTransaction(TenantAwareModel):
    """Mouvement de crédit ou débit de points de fidélité."""

    class TransactionType(models.TextChoices):
        EARN = "earn", _("Gain")
        REDEEM = "redeem", _("Utilisation")
        EXPIRE = "expire", _("Expiration")
        ADJUST = "adjust", _("Ajustement manuel")

    account = models.ForeignKey(
        LoyaltyAccount,
        on_delete=models.CASCADE,
        related_name="transactions",
    )
    transaction_type = models.CharField(
        max_length=20,
        choices=TransactionType.choices,
        db_index=True,
    )
    # FIX: bornes pour éviter les valeurs aberrantes.
    points_delta = models.IntegerField(
        validators=[
            MinValueValidator(-MAX_POINTS),
            MaxValueValidator(MAX_POINTS),
        ],
    )
    # FIX: balance_after >= 0.
    balance_after = models.IntegerField(
        validators=[
            MinValueValidator(0),
            MaxValueValidator(MAX_POINTS),
        ],
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loyalty_transactions",
    )
    pos_sale = models.ForeignKey(
        "pos.POSSale",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loyalty_transactions",
    )
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "loyalty_transaction"
        verbose_name = _("Transaction de fidélité")
        verbose_name_plural = _("Transactions de fidélité")
        ordering = ["-created_at"]
        constraints = [
            # FIX: signe cohérent avec le type.
            models.CheckConstraint(
                check=(
                    Q(transaction_type__in=("earn", "adjust"), points_delta__gt=0)
                    | Q(
                        transaction_type__in=("redeem", "expire"),
                        points_delta__lt=0,
                    )
                ),
                name="loyalty_tx_sign_matches_type",
            ),
            # FIX: balance_after >= 0.
            models.CheckConstraint(
                check=Q(balance_after__gte=0),
                name="loyalty_tx_balance_non_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "account", "created_at"]),
            models.Index(fields=["tenant", "account", "transaction_type"]),
        ]

    def __str__(self) -> str:
        sign = "+" if (self.points_delta or 0) > 0 else ""
        return (
            f"{self.transaction_type} {sign}{self.points_delta} → "
            f"{self.balance_after} pts"
        )

    def clean(self):
        super().clean()

        # --- 1. Cohérence account ↔ tenant ------------------------------
        if self.account_id and self.tenant_id:
            try:
                account_tenant_id = self.account.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"account": _("Le compte de fidélité n'existe pas.")}
                )
            if account_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"account": _("Le compte appartient à un autre tenant.")}
                )

        # --- 2. Cohérence order / pos_sale ↔ tenant --------------------
        for field_name in ("order", "pos_sale"):
            related_id = getattr(self, f"{field_name}_id", None)
            if not related_id:
                continue
            try:
                related_tenant_id = getattr(self, field_name).tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {field_name: _("La ressource liée n'existe pas.")}
                )
            if self.tenant_id and related_tenant_id != self.tenant_id:
                raise ValidationError(
                    {field_name: _("La ressource appartient à un autre tenant.")}
                )

        # --- 3. Signe du delta cohérent avec le type -------------------
        delta = self.points_delta
        if delta is not None:
            if self.transaction_type in INBOUND_TX and delta <= 0:
                raise ValidationError(
                    {"points_delta": _("Une transaction 'gain' ou 'ajustement' doit être positive.")}
                )
            if self.transaction_type in OUTBOUND_TX and delta >= 0:
                raise ValidationError(
                    {"points_delta": _("Une transaction 'utilisation' ou 'expiration' doit être négative.")}
                )

        # --- 4. balance_after >= 0 -------------------------------------
        if self.balance_after is not None and self.balance_after < 0:
            raise ValidationError(
                {"balance_after": _("Le solde après mouvement ne peut pas être négatif.")}
            )

        # --- 5. Pour REDEEM : minimum de points ------------------------
        if self.transaction_type == self.TransactionType.REDEEM and self.account_id:
            try:
                program = LoyaltyProgram.objects.filter(
                    tenant_id=self.account.tenant_id
                ).first()
            except ObjectDoesNotExist:
                program = None
            if program is not None and abs(delta) < program.min_redeem_points:
                raise ValidationError(
                    {
                        "points_delta": _(
                            "Le nombre de points à utiliser (%(pts)s) est "
                            "inférieur au minimum autorisé (%(min)s)."
                        )
                        % {"pts": abs(delta), "min": program.min_redeem_points}
                    }
                )

        # --- 6. Pour REDEEM : ne pas dépasser le solde -----------------
        if self.transaction_type == self.TransactionType.REDEEM and self.account_id:
            try:
                current_balance = self.account.points_balance
            except ObjectDoesNotExist:
                current_balance = None
            if (
                current_balance is not None
                and delta is not None
                and current_balance + delta < 0
            ):
                raise ValidationError(
                    {
                        "points_delta": _(
                            "Le solde de points (%(bal)s) est insuffisant "
                            "pour ce retrait (%(delta)s)."
                        )
                        % {"bal": current_balance, "delta": delta}
                    }
                )

    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/compte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.account_id:
            self.tenant_id = self.account.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

        # NOTE: la mise à jour de `LoyaltyAccount.points_balance` et
        # `lifetime_points` doit être faite dans un service transactionnel
        # (`LoyaltyService.record_transaction()`) avec `select_for_update()`
        # sur `LoyaltyAccount` pour éviter les races.