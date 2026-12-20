from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel

# Tolérance d'arrondi pour la vérification arithmétique (millimes)
AMOUNT_TOLERANCE = Decimal("0.001")
# Timbre fiscal tunisien standard
DEFAULT_FISCAL_STAMP = Decimal("1.000")


class Invoice(TenantAwareModel):
    """
    Facture ou ticket fiscal conforme au marché tunisien
    (Matricule Fiscal, ventilation TVA multi-taux, Timbre Fiscal 1.000 TND).
    """

    class InvoiceType(models.TextChoices):
        B2C_RECEIPT = "b2c_receipt", _("Ticket / Facture B2C")
        B2B_INVOICE = "b2b_invoice", _("Facture B2B")
        CREDIT_NOTE = "credit_note", _("Avoir")
        SAAS_INVOICE = "saas_invoice", _("Facture Abonnement SaaS")

    class Status(models.TextChoices):
        DRAFT = "draft", _("Brouillon")
        ISSUED = "issued", _("Émise")
        CANCELLED = "cancelled", _("Annulée")

    # --- Origine de la facture (au moins une selon le type) ---
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
        verbose_name=_("Succursale"),
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
        verbose_name=_("Commande"),
    )
    pos_sale = models.ForeignKey(
        "pos.POSSale",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
        verbose_name=_("Vente POS"),
    )
    subscription = models.ForeignKey(
        "subscriptions.Subscription",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="invoices",
        verbose_name=_("Abonnement"),
    )
    # Pour les avoirs : référence à la facture d'origine
    original_invoice = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="credit_notes",
        verbose_name=_("Facture d'origine"),
    )

    # --- Identification ---
    invoice_number = models.CharField(_("Numéro de facture"), max_length=50)
    invoice_type = models.CharField(
        _("Type de facture"),
        max_length=20,
        choices=InvoiceType.choices,
        default=InvoiceType.B2C_RECEIPT,
    )
    status = models.CharField(
        _("Statut"),
        max_length=20,
        choices=Status.choices,
        default=Status.ISSUED,
        db_index=True,
    )

    # --- Coordonnées fiscales figées à l'émission ---
    issuer_tax_id = models.CharField(_("MF Émetteur"), max_length=50, blank=True)
    customer_name = models.CharField(_("Nom du client"), max_length=200)
    customer_tax_id = models.CharField(_("MF Client"), max_length=50, blank=True)
    customer_address = models.CharField(_("Adresse client"), max_length=255, blank=True)

    # --- Montants (TND, 3 décimales = millimes) ---
    subtotal_ht = models.DecimalField(
        _("Total HT (TND)"),
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    vat_amount = models.DecimalField(
        _("Total TVA (TND)"),
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    fiscal_stamp_amount = models.DecimalField(
        _("Timbre Fiscal (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    total_ttc = models.DecimalField(
        _("Total TTC (TND)"),
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    vat_breakdown = models.JSONField(
        _("Ventilation TVA"),
        default=dict,
        blank=True,
        help_text=_(
            "Format attendu : {\"<taux>\": {\"base\": <montant_ht>, \"amount\": <montant_tva>}}. "
            "Exemple : {\"19\": {\"base\": 100.000, \"amount\": 19.000}}"
        ),
    )
    pdf_file = models.FileField(
        _("Fichier PDF"),
        upload_to="invoices/pdfs/",
        null=True,
        blank=True,
    )

    # --- Cycle de vie ---
    issued_at = models.DateTimeField(
        _("Émise le"),
        null=True,
        blank=True,
        db_index=True,
        help_text=_("Renseigné uniquement lorsque le statut passe à « Émise »."),
    )
    cancelled_at = models.DateTimeField(_("Annulée le"), null=True, blank=True)
    cancelled_reason = models.TextField(_("Motif d'annulation"), blank=True)

    class Meta:
        db_table = "invoices_invoice"
        verbose_name = _("Facture")
        verbose_name_plural = _("Factures")
        ordering = ("-issued_at", "-created_at")
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "invoice_number"],
                name="uniq_invoice_num_tenant",
            ),
            models.CheckConstraint(
                check=models.Q(total_ttc__gte=models.F("subtotal_ht")),
                name="invoice_total_ttc_gte_ht",
            ),
        ]
        indexes = [
            models.Index(
                fields=["tenant", "status"],
                name="invoice_tenant_status_idx",
            ),
            models.Index(
                fields=["tenant", "issued_at"],
                name="invoice_tenant_issued_idx",
            ),
            models.Index(
                fields=["tenant", "invoice_type"],
                name="invoice_tenant_type_idx",
            ),
            models.Index(fields=["invoice_number"], name="invoice_number_idx"),
        ]

    # ------------------------------------------------------------------ #
    #  Helpers                                                            #
    # ------------------------------------------------------------------ #
    def __str__(self) -> str:
        return f"{self.invoice_number} — {self.customer_name} ({self.get_status_display()})"

    @property
    def expected_total_ttc(self) -> Decimal:
        """Total TTC attendu d'après les composantes."""
        return (self.subtotal_ht or Decimal("0")) + \
               (self.vat_amount or Decimal("0")) + \
               (self.fiscal_stamp_amount or Decimal("0"))

    # ------------------------------------------------------------------ #
    #  Validation                                                         #
    # ------------------------------------------------------------------ #
    def clean(self) -> None:
        super().clean()
        errors: dict[str, str] = {}

        # 1) Cohérence arithmétique TTC
        if self.subtotal_ht is not None and self.vat_amount is not None \
                and self.total_ttc is not None and self.fiscal_stamp_amount is not None:
            if abs(self.total_ttc - self.expected_total_ttc) > AMOUNT_TOLERANCE:
                errors["total_ttc"] = _(
                    "Le total TTC (%(ttc)s) ne correspond pas à HT + TVA + Timbre (%(exp)s)."
                ) % {"ttc": self.total_ttc, "exp": self.expected_total_ttc}

        # 2) issued_at obligatoire si ISSUED, interdit sinon
        if self.status == self.Status.ISSUED and not self.issued_at:
            errors["issued_at"] = _("Une facture émise doit avoir une date d'émission.")
        if self.status == self.Status.DRAFT and self.issued_at:
            errors["issued_at"] = _("Un brouillon ne doit pas avoir de date d'émission.")

        # 3) Annulation : date + motif obligatoires
        if self.status == self.Status.CANCELLED:
            if not self.cancelled_at:
                errors["cancelled_at"] = _("Une facture annulée doit avoir une date d'annulation.")
            if not self.cancelled_reason:
                errors["cancelled_reason"] = _("Une facture annulée doit avoir un motif.")

        # 4) MF émetteur obligatoire à l'émission
        if self.status == self.Status.ISSUED and not self.issuer_tax_id:
            errors["issuer_tax_id"] = _("Le matricule fiscal de l'émetteur est obligatoire.")

        # 5) Avoir : référence à une facture d'origine
        if self.invoice_type == self.InvoiceType.CREDIT_NOTE and not self.original_invoice_id:
            errors["original_invoice"] = _("Un avoir doit référencer la facture d'origine.")

        # 6) Timbre fiscal : nul pour un avoir
        if self.invoice_type == self.InvoiceType.CREDIT_NOTE and self.fiscal_stamp_amount:
            errors["fiscal_stamp_amount"] = _("Un avoir ne comporte pas de timbre fiscal.")

        # 7) Origine : au moins un lien pour les factures non-avoir
        if self.invoice_type != self.InvoiceType.CREDIT_NOTE:
            if not any([self.order_id, self.pos_sale_id, self.subscription_id]):
                errors["order"] = _(
                    "Une facture doit être rattachée à une commande, une vente POS ou un abonnement."
                )

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        """Force la validation métier avant persistance."""
        self.full_clean(exclude=None, validate_unique=False)
        return super().save(*args, **kwargs)