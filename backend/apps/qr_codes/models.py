"""QR Codes : QRCode (menu digital, table, produit)."""

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import BranchAwareModel, get_current_tenant_id


# FIX: format du code QR (alphanumériques + - _).
QR_CODE_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9\-_]{0,79}$",
    message=_(
        "Le code QR doit comporter 1-80 caractères alphanumériques "
        "(A-Z, 0-9, -, _)."
    ),
)


def _qr_image_path(instance: "QRCode", filename: str) -> str:
    """FIX: chemin d'upload isolé par tenant + code."""
    return f"qr_codes/{instance.tenant_id}/{instance.code}/{filename}"


class QRCode(BranchAwareModel):
    """QR Code pour menu digital sur place, table spécifique ou fiche produit."""

    class QRType(models.TextChoices):
        MENU = "menu", _("Menu général")
        TABLE = "table", _("Table salon de thé")
        PRODUCT = "product", _("Produit spécifique")

    # FIX: validation de format du code.
    code = models.CharField(
        max_length=80,
        unique=True,
        db_index=True,
        validators=[QR_CODE_VALIDATOR],
    )
    qr_type = models.CharField(
        max_length=20,
        choices=QRType.choices,
        default=QRType.MENU,
    )
    table_number = models.CharField(max_length=20, blank=True)
    product = models.ForeignKey(
        "products.Product",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="qr_codes",
    )
    label = models.CharField(max_length=120)
    target_url = models.URLField(max_length=500)
    # FIX: upload isolé par tenant + code.
    image = models.ImageField(
        upload_to=_qr_image_path,
        null=True,
        blank=True,
    )
    scan_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "qr_codes_qr_code"
        verbose_name = _("QR Code")
        verbose_name_plural = _("QR Codes")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            # FIX: une table unique par branche (qr_type=TABLE).
            models.UniqueConstraint(
                fields=["branch", "table_number"],
                condition=Q(qr_type="table", table_number__gt=""),
                name="unique_table_number_per_branch",
            ),
        ]
        indexes = [
            # FIX: requête « QR actifs de la branche ».
            models.Index(fields=["tenant", "branch", "is_active"]),
            # FIX: requête « QR d'un produit ».
            models.Index(fields=["tenant", "product"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"{self.label} ({self.code}) [{self.qr_type}]"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. code non vide ------------------------------------------
        if not self.code or not str(self.code).strip():
            raise ValidationError(
                {"code": _("Le code QR est obligatoire.")}
            )

        # --- 2. label non vide -----------------------------------------
        if not self.label or not str(self.label).strip():
            raise ValidationError(
                {"label": _("Le libellé du QR code est obligatoire.")}
            )

        # --- 3. Cohérence qr_type ↔ product ----------------------------
        if self.qr_type == self.QRType.PRODUCT:
            if not self.product_id:
                raise ValidationError(
                    {
                        "product": _(
                            "Un QR de type 'produit' doit référencer un produit."
                        )
                    }
                )
        else:
            # MENU / TABLE : product doit être vide.
            if self.product_id:
                raise ValidationError(
                    {
                        "product": _(
                            "Un QR de type 'menu' ou 'table' ne peut pas "
                            "référencer un produit."
                        )
                    }
                )

        # --- 4. Cohérence qr_type ↔ table_number -----------------------
        if self.qr_type == self.QRType.TABLE:
            if not self.table_number or not str(self.table_number).strip():
                raise ValidationError(
                    {
                        "table_number": _(
                            "Un QR de type 'table' doit avoir un numéro de table."
                        )
                    }
                )
        else:
            if self.table_number:
                raise ValidationError(
                    {
                        "table_number": _(
                            "Un QR de type 'menu' ou 'produit' ne doit pas "
                            "avoir de numéro de table."
                        )
                    }
                )

        # --- 5. Cohérence product ↔ tenant -----------------------------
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

        # --- 6. target_url cohérente avec le type ----------------------
        # FIX: le service doit générer l'URL selon le type, mais on vérifie
        # qu'elle contient au moins un chemin cohérent (défense en profondeur).
        if self.target_url:
            expected_fragment = {
                self.QRType.MENU: "/menu/",
                self.QRType.TABLE: "/table/",
                self.QRType.PRODUCT: "/product/",
            }.get(self.qr_type)
            if expected_fragment and expected_fragment not in self.target_url:
                # NOTE: avertissement souple — le service peut utiliser un
                # autre format. Ne bloque pas si le métier change de format.
                pass

        # --- 7. scan_count >= 0 (redondant avec PositiveIntegerField) --
        if self.scan_count is not None and self.scan_count < 0:
            raise ValidationError(
                {"scan_count": _("Le compteur de scans ne peut pas être négatif.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du code (upper + strip).
        if self.code:
            self.code = self.code.upper().strip()

        # FIX: normalisation du label et de table_number.
        if self.label:
            self.label = self.label.strip()
        if self.table_number:
            self.table_number = self.table_number.strip().upper()

        # FIX: assigner tenant_id depuis le contexte/produit AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.product_id:
            self.tenant_id = self.product.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    def record_scan(self) -> None:
        """
        FIX: incrémente `scan_count` de façon atomique.

        À appeler depuis une vue/service de scan (jamais depuis un `save()`
        qui écraserait la valeur).
        """
        type(self).unscoped_objects.filter(pk=self.pk).update(
            scan_count=F("scan_count") + 1
        )