"""Catalogue produits : Product, ProductImage, BranchProductAvailability."""

from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from apps.core.models import (
    BranchAwareModel,
    TenantAwareModel,
    get_current_tenant_id,
)


# ---------------------------------------------------------------------------
# Helpers chemins d'upload isolés par tenant
# ---------------------------------------------------------------------------
def _product_image_path(instance: "ProductImage", filename: str) -> str:
    return f"products/{instance.tenant_id}/{instance.product_id}/{filename}"


# ---------------------------------------------------------------------------
# Product
# ---------------------------------------------------------------------------
class Product(TenantAwareModel):
    """Produit pâtissier ou boulanger du catalogue d'un tenant."""

    class ProductType(models.TextChoices):
        STANDARD = "standard", _("Produit standard")
        CUSTOM_CAKE = "custom_cake", _("Gâteau personnalisable")
        BOX_PACK = "box_pack", _("Coffret / Assortiment")

    category = models.ForeignKey(
        "categories.Category",
        on_delete=models.PROTECT,
        related_name="products",
    )
    name = models.JSONField(default=dict)
    slug = models.SlugField(max_length=120)
    sku = models.CharField(max_length=60, blank=True)
    # FIX: barcode indexé + unicité par tenant quand renseigné.
    barcode = models.CharField(max_length=64, blank=True, db_index=True)
    short_description = models.JSONField(default=dict, blank=True)
    description = models.JSONField(default=dict, blank=True)

    product_type = models.CharField(
        max_length=20,
        choices=ProductType.choices,
        default=ProductType.STANDARD,
    )
    base_price = models.DecimalField(
        _("Prix de base TTC (TND)"),
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    # FIX: borne supérieure (TVA <= 100 %).
    tax_rate = models.DecimalField(
        _("Taux de TVA (%)"),
        max_digits=5,
        decimal_places=2,
        default=Decimal("19.00"),
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("100.00")),
        ],
    )
    # FIX: durée de préparation >= 1 min.
    preparation_time_minutes = models.PositiveIntegerField(
        default=30,
        validators=[MinValueValidator(1)],
    )
    allergens = models.JSONField(default=list, blank=True)

    is_customizable = models.BooleanField(default=False)
    is_available_online = models.BooleanField(default=True, db_index=True)
    is_available_pos = models.BooleanField(default=True, db_index=True)
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "products_product"
        verbose_name = _("Produit")
        verbose_name_plural = _("Produits")
        # FIX: ordre déterministe + utile catalogue.
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "slug"],
                name="unique_product_slug_per_tenant",
            ),
            # FIX: barcode unique par tenant quand renseigné.
            models.UniqueConstraint(
                fields=["tenant", "barcode"],
                condition=~Q(barcode=""),
                name="unique_product_barcode_per_tenant",
            ),
            # FIX: sku unique par tenant quand renseigné.
            models.UniqueConstraint(
                fields=["tenant", "sku"],
                condition=~Q(sku=""),
                name="unique_product_sku_per_tenant",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "category", "is_active"]),
            # FIX: index pour la vitrine (produits en ligne actifs).
            models.Index(fields=["tenant", "is_available_online", "is_active"]),
        ]

    def __str__(self) -> str:
        # FIX: guard None + fallback multi-langue puis slug.
        if isinstance(self.name, dict):
            label = (
                self.name.get("fr")
                or self.name.get("ar")
                or self.name.get("en")
            )
        else:
            label = str(self.name) if self.name else None
        return label or self.slug or f"Product ({self.pk})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. name : au moins une langue ------------------------------
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom du produit doit contenir au moins une langue.")}
            )

        # --- 2. Cohérence catégorie ↔ tenant ---------------------------
        if self.category_id and self.tenant_id:
            try:
                category_tenant_id = self.category.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"category": _("La catégorie sélectionnée n'existe pas.")}
                )
            if category_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"category": _("La catégorie appartient à un autre tenant.")}
                )

        # --- 3. Cohérence is_customizable ↔ product_type ---------------
        # FIX: un gâteau personnalisable doit être marqué customizable
        # (l'inverse n'est pas imposé — un STANDARD peut être customizable).
        if (
            self.product_type == self.ProductType.CUSTOM_CAKE
            and not self.is_customizable
        ):
            raise ValidationError(
                {
                    "is_customizable": _(
                        "Un produit de type 'gâteau personnalisable' doit "
                        "avoir is_customizable=True."
                    )
                }
            )

        # --- 4. allergens : liste de strings uniques --------------------
        if self.allergens is None:
            raise ValidationError(
                {"allergens": _("La liste des allergènes est obligatoire (peut être vide).")}
            )
        if not isinstance(self.allergens, list):
            raise ValidationError(
                {"allergens": _("Doit être une liste de codes allergènes.")}
            )
        for item in self.allergens:
            if not isinstance(item, str) or not item.strip():
                raise ValidationError(
                    {"allergens": _("Chaque allergène doit être une chaîne non vide.")}
                )
        if len(set(self.allergens)) != len(self.allergens):
            raise ValidationError(
                {"allergens": _("Les allergènes doivent être uniques.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation slug + auto-génération depuis name.
        if self.slug:
            self.slug = slugify(self.slug.lower().strip())
        elif self.name:
            for lang in ("fr", "ar", "en"):
                if isinstance(self.name, dict) and self.name.get(lang):
                    self.slug = slugify(self.name[lang])
                    break

        # FIX: normalisation sku / barcode (trim, upper pour sku).
        if self.sku:
            self.sku = self.sku.upper().strip()
        if self.barcode:
            self.barcode = self.barcode.strip()

        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        # FIX: exécute clean() + validateurs + validate_unique + validate_constraints.
        self.full_clean()

        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# ProductImage
# ---------------------------------------------------------------------------
class ProductImage(TenantAwareModel):
    """Galerie d'images d'un produit."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="images",
    )
    # FIX: upload isolé par tenant + par produit.
    image = models.ImageField(upload_to=_product_image_path)
    alt_text = models.JSONField(default=dict, blank=True)
    is_primary = models.BooleanField(default=False)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "products_image"
        verbose_name = _("Image produit")
        verbose_name_plural = _("Images produit")
        ordering = ["sort_order", "created_at"]
        constraints = [
            # FIX: une seule image primaire par produit.
            models.UniqueConstraint(
                fields=["product"],
                condition=Q(is_primary=True),
                name="unique_primary_image_per_product",
            ),
        ]

    def __str__(self) -> str:
        return f"Image de {self.product.slug} (#{self.pk})"

    # -----------------------------------------------------------------------
    # Validation
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: cohérence produit ↔ tenant (empêche la fuite cross-tenant).
        if self.product_id and self.tenant_id:
            try:
                product_tenant_id = self.product.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"product": _("Le produit sélectionné n'existe pas.")}
                )
            if product_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"product": _("Le produit appartient à un autre tenant.")}
                )

        # FIX: alt_text doit être un dict.
        if self.alt_text is not None and not isinstance(self.alt_text, dict):
            raise ValidationError(
                {"alt_text": _("Le texte alternatif doit être un objet JSON.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        # FIX: si le produit est fourni sans tenant, on le dérive du produit.
        if self.tenant_id is None and self.product_id:
            self.tenant_id = self.product.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# BranchProductAvailability
# ---------------------------------------------------------------------------
class BranchProductAvailability(BranchAwareModel):
    """Disponibilité et surcharge de prix/stock comptoir d'un produit par succursale."""

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="branch_availabilities",
    )
    is_available = models.BooleanField(default=True, db_index=True)
    price_override = models.DecimalField(
        _("Prix spécifique succursale (TND)"),
        max_digits=12,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    daily_stock_limit = models.PositiveIntegerField(
        null=True,
        blank=True,
        # FIX: stock limite >= 1 (0 = pas de stock, ambigu avec is_available).
        validators=[MinValueValidator(1)],
    )

    class Meta:
        db_table = "products_branch_availability"
        verbose_name = _("Disponibilité produit par succursale")
        verbose_name_plural = _("Disponibilités produit par succursale")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "product"],
                name="unique_product_per_branch",
            ),
            # FIX: un produit non disponible ne peut pas avoir de stock limite.
            models.CheckConstraint(
                check=(
                    Q(is_available=True)
                    | Q(daily_stock_limit__isnull=True)
                ),
                name="unavailable_product_has_no_stock_limit",
            ),
        ]
        indexes = [
            # FIX: requête fréquente « produits dispo dans la branche X ».
            models.Index(fields=["tenant", "branch", "is_available"]),
        ]

    def __str__(self) -> str:
        return f"{self.product.slug} @ {self.branch_id} ({'dispo' if self.is_available else 'indispo'})"

    # -----------------------------------------------------------------------
    # Validation
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: cohérence produit ↔ tenant (empêche la fuite cross-tenant).
        if self.product_id and self.tenant_id:
            try:
                product_tenant_id = self.product.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"product": _("Le produit sélectionné n'existe pas.")}
                )
            if product_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"product": _("Le produit appartient à un autre tenant.")}
                )

        # FIX: cohérence is_available ↔ daily_stock_limit.
        if not self.is_available and self.daily_stock_limit is not None:
            raise ValidationError(
                {
                    "daily_stock_limit": _(
                        "Un produit indisponible ne peut pas avoir de stock limite."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id avant full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.product_id:
            self.tenant_id = self.product.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)