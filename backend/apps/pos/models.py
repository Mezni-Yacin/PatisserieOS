"""Point de vente : POSSale et POSSaleItem."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import (
    BranchAwareModel,
    TenantAwareModel,
    get_current_tenant_id,
)


# FIX: format du numéro de vente POS (ex: POS-2025-000123).
SALE_NUMBER_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9\-_/]{0,39}$",
    message=_(
        "Le numéro de vente doit comporter 1-40 caractères "
        "alphanumériques (A-Z, 0-9, -, _, /)."
    ),
)


# FIX: modes de paiement alignés sur Payment.Method.
class POSPaymentMethod(models.TextChoices):
    CASH = "cash", _("Espèces")
    CARD_TPE = "card_tpe", _("Carte bancaire (TPE)")
    LOYALTY_WALLET = "loyalty_wallet", _("Points fidélité")


# FIX: transitions autorisées pour une vente POS.
ALLOWED_SALE_TRANSITIONS = {
    "completed": {"voided", "refunded"},
    "voided": set(),      # état terminal
    "refunded": set(),    # état terminal
}


# ---------------------------------------------------------------------------
# POSSale
# ---------------------------------------------------------------------------
class POSSale(BranchAwareModel):
    """Vente directe enregistrée au comptoir POS."""

    class Status(models.TextChoices):
        COMPLETED = "completed", _("Finalisée")
        VOIDED = "voided", _("Annulée")
        REFUNDED = "refunded", _("Remboursée")

    cash_session = models.ForeignKey(
        "cash_register.CashSession",
        on_delete=models.PROTECT,
        related_name="sales",
    )
    cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="pos_sales",
    )
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="pos_sales",
    )

    # FIX: validation de format du numéro de vente.
    sale_number = models.CharField(
        max_length=40,
        validators=[SALE_NUMBER_VALIDATOR],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.COMPLETED,
        db_index=True,
    )

    # FIX: validateurs sur tous les montants.
    subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    discount_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    tax_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    grand_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    # FIX: choices sur payment_method.
    payment_method = models.CharField(
        max_length=30,
        choices=POSPaymentMethod.choices,
        default=POSPaymentMethod.CASH,
    )
    amount_tendered = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    change_due = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    receipt_printed = models.BooleanField(default=False)
    idempotency_key = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = "pos_sale"
        verbose_name = _("Vente POS")
        verbose_name_plural = _("Ventes POS")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "sale_number"],
                name="unique_pos_sale_num_per_tenant",
            ),
            # FIX: idempotence scopée par tenant, uniquement si la clé est
            # renseignée (NULLs multiples autorisés de fait).
            models.UniqueConstraint(
                fields=["tenant", "idempotency_key"],
                condition=Q(idempotency_key__isnull=False),
                name="unique_pos_idemp_per_tenant",
            ),
        ]
        indexes = [
            # FIX: requêtes fréquentes.
            models.Index(fields=["tenant", "status", "created_at"]),
            models.Index(fields=["tenant", "cash_session"]),
            models.Index(fields=["tenant", "cashier"]),
            models.Index(fields=["tenant", "branch", "status"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"#{self.sale_number} ({self.grand_total} TND) [{self.status}]"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def _get_related_tenant_id(self, obj, field_name: str):
        """Retourne le tenant_id d'un objet lié, ou lève une erreur claire."""
        try:
            return obj.tenant_id
        except ObjectDoesNotExist:
            raise ValidationError(
                {field_name: _("La ressource liée n'existe pas.")}
            )

    def clean(self):
        super().clean()

        # --- 1. Cohérence cash_session ↔ branch + tenant + status -------
        if self.cash_session_id:
            try:
                session = self.cash_session
                session_branch_id = session.branch_id
                session_tenant_id = session.tenant_id
                session_status = session.status
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"cash_session": _("La session de caisse n'existe pas.")}
                )

            # FIX: la session doit être ouverte.
            if session_status != "open":
                raise ValidationError(
                    {
                        "cash_session": _(
                            "Impossible d'enregistrer une vente sur une "
                            "session de caisse fermée."
                        )
                    }
                )

            # FIX: la session doit être sur la même branche.
            if self.branch_id and session_branch_id != self.branch_id:
                raise ValidationError(
                    {
                        "cash_session": _(
                            "La session de caisse appartient à une autre branche."
                        )
                    }
                )

            # FIX: la session doit être sur le même tenant.
            if self.tenant_id and session_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"cash_session": _("La session appartient à un autre tenant.")}
                )

        # --- 2. Cohérence customer ↔ tenant -----------------------------
        if self.customer_id and self.tenant_id:
            cust_tenant_id = self._get_related_tenant_id(self.customer, "customer")
            if cust_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"customer": _("Le client appartient à un autre tenant.")}
                )

        # --- 3. Cohérence comptable -------------------------------------
        # FIX: grand_total = subtotal - discount_total + tax_total.
        expected_total = (
            self.subtotal - self.discount_total + self.tax_total
        )
        if expected_total != self.grand_total:
            raise ValidationError(
                {
                    "grand_total": _(
                        "Incohérence comptable : grand_total attendu = "
                        "%(expected)s TND, reçu = %(actual)s TND."
                    )
                    % {"expected": expected_total, "actual": self.grand_total}
                }
            )

        # FIX: la remise ne peut pas dépasser le sous-total.
        if self.discount_total > self.subtotal:
            raise ValidationError(
                {"discount_total": _("La remise ne peut pas dépasser le sous-total.")}
            )

        # --- 4. Encaissement --------------------------------------------
        # FIX: le montant tendu doit couvrir le total.
        if self.amount_tendered < self.grand_total:
            raise ValidationError(
                {
                    "amount_tendered": _(
                        "Le montant tendu (%(tendered)s TND) est inférieur "
                        "au total (%(total)s TND)."
                    )
                    % {"tendered": self.amount_tendered, "total": self.grand_total}
                }
            )

        # FIX: change_due = amount_tendered - grand_total.
        expected_change = self.amount_tendered - self.grand_total
        if expected_change != self.change_due:
            raise ValidationError(
                {
                    "change_due": _(
                        "Incohérence de monnaie : attendu %(expected)s TND, "
                        "reçu %(actual)s TND."
                    )
                    % {"expected": expected_change, "actual": self.change_due}
                }
            )

        # FIX: pas de monnaie rendue sur paiement non-espèces.
        if (
            self.payment_method != POSPaymentMethod.CASH
            and self.change_due > 0
        ):
            raise ValidationError(
                {
                    "change_due": _(
                        "Aucune monnaie ne peut être rendue pour un paiement "
                        "non-espèces."
                    )
                }
            )

        # --- 5. Statut ↔ montants ---------------------------------------
        # FIX: une vente VOIDED doit avoir tous les montants à zéro
        # (annulation comptable avant impact).
        if self.status == self.Status.VOIDED:
            for field in ("subtotal", "discount_total", "tax_total", "grand_total"):
                if getattr(self, field) != Decimal("0.000"):
                    raise ValidationError(
                        {
                            field: _(
                                "Une vente annulée doit avoir tous ses montants "
                                "à zéro."
                            )
                        }
                    )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du numéro de vente.
        if self.sale_number:
            self.sale_number = self.sale_number.upper().strip()

        # FIX: assigner tenant_id depuis le contexte/session AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.cash_session_id:
            self.tenant_id = self.cash_session.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Machine à états
    # -----------------------------------------------------------------------
    def can_transition_to(self, new_status: str) -> bool:
        """FIX: vérifie qu'une transition est autorisée."""
        return new_status in ALLOWED_SALE_TRANSITIONS.get(self.status, set())

    def transition_to(self, new_status: str) -> None:
        """
        FIX: transition atomique vers un état terminal (VOIDED / REFUNDED).

        À appeler depuis un service POS, jamais directement en vue.
        """
        if not self.can_transition_to(new_status):
            raise ValidationError(
                _("Transition de vente invalide : %(current)s → %(new)s.")
                % {"current": self.status, "new": new_status}
            )

        self.status = new_status
        if new_status == self.Status.VOIDED:
            # Annulation : montants à zéro (impact comptable neutre).
            self.subtotal = Decimal("0.000")
            self.discount_total = Decimal("0.000")
            self.tax_total = Decimal("0.000")
            self.grand_total = Decimal("0.000")
            self.amount_tendered = Decimal("0.000")
            self.change_due = Decimal("0.000")

        self.full_clean()
        self.save()


# ---------------------------------------------------------------------------
# POSSaleItem
# ---------------------------------------------------------------------------
class POSSaleItem(TenantAwareModel):
    """Article vendu sur un ticket POS."""

    pos_sale = models.ForeignKey(
        POSSale,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        "products.Product",
        on_delete=models.PROTECT,
        related_name="pos_items",
    )
    variant = models.ForeignKey(
        "product_variants.ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="pos_items",
    )
    product_name_snapshot = models.JSONField(default=dict)

    # FIX: borne supérieure.
    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(9999)],
    )
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    # FIX: taux de TVA borné [0, 100].
    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("19.00"),
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("100.00")),
        ],
    )
    line_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    class Meta:
        db_table = "pos_sale_item"
        # FIX: verbose_name + ordering manquants.
        verbose_name = _("Article de vente POS")
        verbose_name_plural = _("Articles de vente POS")
        ordering = ["created_at"]
        indexes = [
            # FIX: requête « articles d'une vente » + « articles d'un produit ».
            models.Index(fields=["tenant", "pos_sale"]),
            models.Index(fields=["tenant", "product"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"{self.quantity}× {self.product.slug} @ {self.unit_price} TND"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence pos_sale ↔ tenant -----------------------------
        if self.pos_sale_id and self.tenant_id:
            try:
                sale_tenant_id = self.pos_sale.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"pos_sale": _("La vente n'existe pas.")}
                )
            if sale_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"pos_sale": _("La vente appartient à un autre tenant.")}
                )

        # --- 2. Cohérence product ↔ tenant ------------------------------
        if self.product_id and self.tenant_id:
            try:
                product_tenant_id = self.product.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"product": _("Le produit n'existe pas.")}
                )
            if product_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"product": _("Le produit appartient à un autre tenant.")}
                )

        # --- 3. Cohérence variant ↔ product + tenant --------------------
        if self.variant_id:
            try:
                variant = self.variant
                variant_product_id = variant.product_id
                variant_tenant_id = variant.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"variant": _("La variante n'existe pas.")}
                )

            # FIX: la variante doit appartenir au produit de la ligne.
            if self.product_id and variant_product_id != self.product_id:
                raise ValidationError(
                    {
                        "variant": _(
                            "La variante sélectionnée n'appartient pas à ce produit."
                        )
                    }
                )

            # FIX: la variante doit appartenir au même tenant.
            if self.tenant_id and variant_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"variant": _("La variante appartient à un autre tenant.")}
                )

        # --- 4. Cohérence comptable -------------------------------------
        # FIX: line_total = quantity × unit_price.
        if (
            self.quantity is not None
            and self.unit_price is not None
            and self.line_total is not None
        ):
            expected_total = self.quantity * self.unit_price
            if expected_total != self.line_total:
                raise ValidationError(
                    {
                        "line_total": _(
                            "Incohérence comptable : line_total attendu = "
                            "%(expected)s TND, reçu = %(actual)s TND."
                        )
                        % {"expected": expected_total, "actual": self.line_total}
                    }
                )

        # --- 5. Snapshot obligatoire ------------------------------------
        # FIX: le nom du produit est requis pour l'historique.
        if (
            not isinstance(self.product_name_snapshot, dict)
            or not self.product_name_snapshot
        ):
            raise ValidationError(
                {
                    "product_name_snapshot": _(
                        "Le snapshot du nom du produit est obligatoire."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/vente AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.pos_sale_id:
            self.tenant_id = self.pos_sale.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)