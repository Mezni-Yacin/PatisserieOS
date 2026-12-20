"""Variantes de produits (ProductVariant)."""

from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


# FIX: validation du format SKU (1-60 caractères alphanumériques, -, _).
VARIANT_SKU_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9\-_]{0,59}$",
    message=_(
        "Le SKU doit comporter 1-60 caractères alphanumériques "
        "(A-Z, 0-9, -, _)."
    ),
)


class ProductVariant(TenantAwareModel):
    """Déclinaison d'un produit (ex: 6 parts, 12 parts, 500g, 1kg, boîte de 24 pièces)."""

    product = models.ForeignKey(
        "products.Product",
        on_delete=models.CASCADE,
        related_name="variants",
    )
    name = models.JSONField(default=dict)

    # FIX: validation de format du SKU.
    sku = models.CharField(
        max_length=60,
        validators=[VARIANT_SKU_VALIDATOR],
    )
    barcode = models.CharField(max_length=64, blank=True, db_index=True)

    price = models.DecimalField(
        _("Prix de vente TTC (TND)"),
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    cost_price = models.DecimalField(
        _("Coût de revient estimé (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    # FIX: poids >= 1 g si renseigné.
    weight_grams = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    # FIX: parts >= 1 si renseigné.
    servings = models.PositiveSmallIntegerField(
        _("Nombre de parts"),
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )

    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "product_variants_variant"
        verbose_name = _("Variante de produit")
        verbose_name_plural = _("Variantes de produit")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "sku"],
                name="unique_variant_sku_per_tenant",
            ),
            # FIX: une seule variante par défaut par produit.
            models.UniqueConstraint(
                fields=["product"],
                condition=Q(is_default=True),
                name="unique_default_variant_per_product",
            ),
            # FIX: barcode unique par tenant quand renseigné.
            models.UniqueConstraint(
                fields=["tenant", "barcode"],
                condition=~Q(barcode=""),
                name="unique_variant_barcode_per_tenant",
            ),
        ]
        indexes = [
            # FIX: requête fréquente « variantes actives du produit X ».
            models.Index(fields=["tenant", "product", "is_active"]),
        ]

    def __str__(self) -> str:
        # FIX: guard None + fallback multi-langue puis SKU.
        if isinstance(self.name, dict):
            label = (
                self.name.get("fr")
                or self.name.get("ar")
                or self.name.get("en")
            )
        else:
            label = str(self.name) if self.name else None
        return f"{self.product} - {label or self.sku}"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. name : au moins une langue ------------------------------
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom de la variante doit contenir au moins une langue.")}
            )

        # --- 2. sku non vide --------------------------------------------
        if not self.sku or not str(self.sku).strip():
            raise ValidationError(
                {"sku": _("Le SKU est obligatoire.")}
            )

        # --- 3. Cohérence produit ↔ tenant -----------------------------
        if self.product_id and self.tenant_id:
            try:
                product_tenant_id = self.product.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"product": _("Le produit parent n'existe pas.")}
                )
            if product_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"product": _("Le produit parent appartient à un autre tenant.")}
                )

        # --- 4. Cohérence prix / coût -----------------------------------
        # NOTE: une marge négative est autorisée (déstockage, promo) mais
        # on laisse le soin au service métier de la tracer explicitement.
        # On bloque uniquement les incohérences évidentes :
        if (
            self.price is not None
            and self.cost_price is not None
            and self.price == 0
            and self.cost_price > 0
        ):
            raise ValidationError(
                {
                    "price": _(
                        "Un prix de vente nul avec un coût de revient positif "
                        "est incohérent."
                    )
                }
            )

        # --- 5. Cohérence is_active / is_default ------------------------
        # FIX: une variante par défaut doit être active.
        if self.is_default and not self.is_active:
            raise ValidationError(
                {"is_active": _("Une variante par défaut doit être active.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation sku / barcode.
        if self.sku:
            self.sku = self.sku.upper().strip()
        if self.barcode:
            self.barcode = self.barcode.strip()

        # FIX: assigner tenant_id depuis le contexte/produit AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.product_id:
            self.tenant_id = self.product.tenant_id

        # FIX: exécute clean() + validateurs + validate_unique + validate_constraints.
        self.full_clean()

        super().save(*args, **kwargs)