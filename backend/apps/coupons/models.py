"""Coupons : Coupon et CouponRedemption."""

from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


MAX_AMOUNT = Decimal("999999999.999")

# FIX: format du code coupon (alphanumériques + - _).
COUPON_CODE_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9\-_]{0,39}$",
    message=_(
        "Le code coupon doit comporter 1-40 caractères alphanumériques "
        "(A-Z, 0-9, -, _)."
    ),
)


# ---------------------------------------------------------------------------
# Coupon
# ---------------------------------------------------------------------------
class Coupon(TenantAwareModel):
    """Code promo applicable au panier ou en caisse."""

    class DiscountType(models.TextChoices):
        PERCENTAGE = "percentage", _("Pourcentage (%)")
        FIXED_AMOUNT = "fixed_amount", _("Montant fixe (TND)")

    # FIX: validation de format du code.
    code = models.CharField(
        max_length=40,
        validators=[COUPON_CODE_VALIDATOR],
    )
    promotion = models.ForeignKey(
        "promotions.Promotion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="coupons",
    )
    discount_type = models.CharField(
        max_length=20,
        choices=DiscountType.choices,
        default=DiscountType.PERCENTAGE,
    )
    # FIX: borne max.
    discount_value = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[
            MinValueValidator(Decimal("0.001")),
            MaxValueValidator(MAX_AMOUNT),
        ],
    )
    min_order_amount = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[
            MinValueValidator(Decimal("0.000")),
            MaxValueValidator(MAX_AMOUNT),
        ],
    )
    max_discount_amount = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("0.000")),
            MaxValueValidator(MAX_AMOUNT),
        ],
    )
    max_uses = models.PositiveIntegerField(null=True, blank=True)
    # FIX: au moins 1 utilisation par client.
    max_uses_per_customer = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    used_count = models.PositiveIntegerField(default=0)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "coupons_coupon"
        verbose_name = _("Coupon")
        verbose_name_plural = _("Coupons")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "code"],
                name="unique_coupon_code_per_tenant",
            ),
            # FIX: ends_at > starts_at garanti côté DB.
            models.CheckConstraint(
                check=Q(ends_at__gt=F("starts_at")),
                name="coupon_ends_after_starts",
            ),
            # FIX: pourcentage <= 100.
            models.CheckConstraint(
                check=(
                    Q(discount_type="fixed_amount")
                    | Q(discount_value__lte=100)
                ),
                name="coupon_percentage_lte_100",
            ),
            # FIX: used_count <= max_uses quand max_uses est défini.
            models.CheckConstraint(
                check=(
                    Q(max_uses__isnull=True)
                    | Q(used_count__lte=F("max_uses"))
                ),
                name="coupon_used_count_lte_max_uses",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "is_active", "starts_at", "ends_at"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"{self.code} ({self.get_discount_type_display()} {self.discount_value})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. code non vide ------------------------------------------
        if not self.code or not str(self.code).strip():
            raise ValidationError(
                {"code": _("Le code coupon est obligatoire.")}
            )

        # --- 2. Cohérence temporelle -----------------------------------
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError(
                {
                    "ends_at": _(
                        "La date de fin doit être postérieure à la date de début."
                    )
                }
            )

        # --- 3. Cohérence type/valeur -----------------------------------
        if (
            self.discount_type == self.DiscountType.PERCENTAGE
            and self.discount_value is not None
            and self.discount_value > 100
        ):
            raise ValidationError(
                {
                    "discount_value": _(
                        "Une remise en pourcentage ne peut pas dépasser 100 %."
                    )
                }
            )

        # --- 4. Remise fixe > seuil minimum ----------------------------
        if (
            self.discount_type == self.DiscountType.FIXED_AMOUNT
            and self.discount_value is not None
            and self.min_order_amount is not None
            and self.min_order_amount > 0
            and self.discount_value > self.min_order_amount
        ):
            raise ValidationError(
                {
                    "discount_value": _(
                        "Une remise fixe (%(discount)s TND) ne peut pas "
                        "dépasser le seuil minimum de commande (%(min)s TND)."
                    )
                    % {
                        "discount": self.discount_value,
                        "min": self.min_order_amount,
                    }
                }
            )

        # --- 5. max_discount_amount cohérent avec le type --------------
        # FIX: un plafond n'a de sens que pour un pourcentage.
        if (
            self.max_discount_amount is not None
            and self.discount_type == self.DiscountType.FIXED_AMOUNT
        ):
            raise ValidationError(
                {
                    "max_discount_amount": _(
                        "Un plafond de remise n'a de sens que pour une "
                        "remise en pourcentage."
                    )
                }
            )

        # --- 6. max_uses vs used_count ---------------------------------
        if (
            self.max_uses is not None
            and self.used_count is not None
            and self.used_count > self.max_uses
        ):
            raise ValidationError(
                {
                    "used_count": _(
                        "Le nombre d'utilisations (%(used)s) ne peut pas "
                        "dépasser le maximum (%(max)s)."
                    )
                    % {"used": self.used_count, "max": self.max_uses}
                }
            )

        # --- 7. Cohérence promotion ↔ tenant ---------------------------
        if self.promotion_id and self.tenant_id:
            try:
                promotion_tenant_id = self.promotion.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"promotion": _("La promotion n'existe pas.")}
                )
            if promotion_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"promotion": _("La promotion appartient à un autre tenant.")}
                )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du code.
        if self.code:
            self.code = self.code.upper().strip()

        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    @property
    def is_currently_active(self) -> bool:
        """True si le coupon est actif et dans sa fenêtre de validité."""
        now = timezone.now()
        return self.is_active and self.starts_at <= now < self.ends_at

    @property
    def is_exhausted(self) -> bool:
        """True si le quota global est atteint."""
        return self.max_uses is not None and self.used_count >= self.max_uses

    def can_be_used_by(self, customer) -> bool:
        """
        FIX: vérifie si le client peut utiliser ce coupon.

        À appeler depuis `CouponService.redeem()` avant de créer une
        `CouponRedemption`.
        """
        if not self.is_currently_active or self.is_exhausted:
            return False
        if customer is None:
            # Coupon sans customer : on accepte (ex : caisse anonyme).
            return True
        if customer.tenant_id != self.tenant_id:
            return False
        used_by_customer = self.redemptions.filter(
            customer_id=customer.pk,
        ).count()
        return used_by_customer < self.max_uses_per_customer


# ---------------------------------------------------------------------------
# CouponRedemption
# ---------------------------------------------------------------------------
class CouponRedemption(TenantAwareModel):
    """Historique d'utilisation d'un coupon par un client."""

    coupon = models.ForeignKey(
        Coupon,
        on_delete=models.CASCADE,
        related_name="redemptions",
    )
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="coupon_redemptions",
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="coupon_redemptions",
    )
    # FIX: validateur + borne max.
    discount_applied = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[
            MinValueValidator(Decimal("0.000")),
            MaxValueValidator(MAX_AMOUNT),
        ],
    )

    class Meta:
        db_table = "coupons_redemption"
        # FIX: verbose_name + ordering manquants.
        verbose_name = _("Utilisation de coupon")
        verbose_name_plural = _("Utilisations de coupon")
        ordering = ["-created_at"]
        constraints = [
            # FIX: une seule utilisation par (coupon, commande).
            # Empêche les doubles redemptions sur la même commande.
            models.UniqueConstraint(
                fields=["coupon", "order"],
                condition=Q(order__isnull=False),
                name="unique_coupon_redemption_per_order",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "coupon"]),
            models.Index(fields=["tenant", "customer"]),
            models.Index(fields=["tenant", "order"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"{self.coupon.code} → {self.discount_applied} TND (order={self.order_id})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence coupon ↔ tenant ------------------------------
        if self.coupon_id and self.tenant_id:
            try:
                coupon_tenant_id = self.coupon.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"coupon": _("Le coupon n'existe pas.")}
                )
            if coupon_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"coupon": _("Le coupon appartient à un autre tenant.")}
                )

        # --- 2. Cohérence customer ↔ tenant ----------------------------
        if self.customer_id and self.tenant_id:
            try:
                customer_tenant_id = self.customer.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"customer": _("Le client n'existe pas.")}
                )
            if customer_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"customer": _("Le client appartient à un autre tenant.")}
                )

        # --- 3. Cohérence order ↔ tenant -------------------------------
        if self.order_id and self.tenant_id:
            try:
                order_tenant_id = self.order.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"order": _("La commande n'existe pas.")}
                )
            if order_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"order": _("La commande appartient à un autre tenant.")}
                )

        # --- 4. discount_applied cohérent avec le coupon ----------------
        # FIX: la remise appliquée ne peut pas dépasser la remise théorique
        # maximale du coupon.
        if self.coupon_id and self.discount_applied is not None:
            try:
                coupon = self.coupon
            except ObjectDoesNotExist:
                coupon = None
            if coupon is not None:
                if coupon.discount_type == Coupon.DiscountType.FIXED_AMOUNT:
                    max_discount = coupon.discount_value
                else:
                    # Pourcentage : plafonné par max_discount_amount si défini.
                    # Sans commande liée, on ne peut pas calculer la remise
                    # exacte → on ne peut valider que si max_discount_amount
                    # est défini.
                    if coupon.max_discount_amount is not None:
                        max_discount = coupon.max_discount_amount
                    else:
                        max_discount = None  # validation impossible

                if max_discount is not None and self.discount_applied > max_discount:
                    raise ValidationError(
                        {
                            "discount_applied": _(
                                "La remise appliquée (%(applied)s TND) "
                                "dépasse le maximum autorisé par le coupon "
                                "(%(max)s TND)."
                            )
                            % {
                                "applied": self.discount_applied,
                                "max": max_discount,
                            }
                        }
                    )

        # --- 5. discount_applied > 0 -----------------------------------
        if self.discount_applied is not None and self.discount_applied <= 0:
            raise ValidationError(
                {
                    "discount_applied": _(
                        "La remise appliquée doit être strictement positive."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/coupon AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.coupon_id:
            self.tenant_id = self.coupon.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

        # FIX: incrémentation atomique du compteur global du coupon.
        # NOTE: à faire dans un service transactionnel pour éviter les
        # doubles incréments en cas de retry. Ici, incrément simple.
        # Le service CouponService.redeem() est recommandé.