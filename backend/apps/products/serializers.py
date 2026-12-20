"""Serializers Product, ProductImage, BranchProductAvailability."""

from django.db import transaction
from rest_framework import serializers

from apps.branches.models import Branch
from apps.categories.models import Category
from apps.product_variants.models import ProductVariant

from .models import BranchProductAvailability, Product, ProductImage


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped
# ---------------------------------------------------------------------------
class TenantScopedCategoryField(serializers.PrimaryKeyRelatedField):
    """FK vers Category, ré-évalué à chaque validation (tenant-scoped)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Category.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Category.objects.all()


class TenantScopedProductField(serializers.PrimaryKeyRelatedField):
    """FK vers Product, ré-évalué à chaque validation (tenant-scoped)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Product.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Product.objects.all()


class TenantScopedBranchField(serializers.PrimaryKeyRelatedField):
    """FK vers Branch, ré-évalué à chaque validation (tenant-scoped)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Branch.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Branch.objects.all()


# ---------------------------------------------------------------------------
# ProductImage
# ---------------------------------------------------------------------------
class ProductImageSerializer(serializers.ModelSerializer):
    """Image d'un produit."""

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    product = TenantScopedProductField(required=True)

    class Meta:
        model = ProductImage
        fields = (
            "id",
            "tenant",
            "product",
            "image",
            "alt_text",
            "is_primary",
            "sort_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return ProductImage.objects.create(tenant=tenant, **validated_data)


class ProductImageListSerializer(serializers.ModelSerializer):
    """Version allégée."""

    class Meta:
        model = ProductImage
        fields = ("id", "image", "is_primary", "sort_order")
        read_only_fields = fields


# ---------------------------------------------------------------------------
# BranchProductAvailability
# ---------------------------------------------------------------------------
class BranchProductAvailabilitySerializer(serializers.ModelSerializer):
    """Disponibilité d'un produit dans une branche."""

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    product = TenantScopedProductField(required=True)
    branch = TenantScopedBranchField(required=True)

    class Meta:
        model = BranchProductAvailability
        fields = (
            "id",
            "tenant",
            "branch",
            "product",
            "is_available",
            "price_override",
            "daily_stock_limit",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        # Cohérence is_available ↔ daily_stock_limit
        is_available = attrs.get(
            "is_available", getattr(self.instance, "is_available", True)
        )
        daily_stock_limit = attrs.get(
            "daily_stock_limit",
            getattr(self.instance, "daily_stock_limit", None),
        )
        if not is_available and daily_stock_limit is not None:
            raise serializers.ValidationError(
                {
                    "daily_stock_limit": (
                        "Un produit indisponible ne peut pas avoir de stock limite."
                    )
                }
            )
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return BranchProductAvailability.objects.create(
            tenant=tenant, **validated_data
        )


class BranchProductAvailabilityListSerializer(serializers.ModelSerializer):
    """Version allégée."""

    branch_code = serializers.CharField(source="branch.code", read_only=True)

    class Meta:
        model = BranchProductAvailability
        fields = (
            "id",
            "branch",
            "branch_code",
            "product",
            "is_available",
            "price_override",
            "daily_stock_limit",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Product
# ---------------------------------------------------------------------------
class ProductVariantReadSerializer(serializers.ModelSerializer):
    """Vue lecture seule des variantes (sans FK complexes)."""

    class Meta:
        model = ProductVariant
        fields = (
            "id",
            "sku",
            "name",
            "price",
            "cost_price",
            "weight_grams",
            "servings",
            "is_default",
            "is_active",
        )
        read_only_fields = fields


class ProductListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    category_name = serializers.JSONField(source="category.name", read_only=True)
    images_count = serializers.IntegerField(source="images.count", read_only=True)

    class Meta:
        model = Product
        fields = (
            "id",
            "name",
            "slug",
            "sku",
            "barcode",
            "category",
            "category_name",
            "product_type",
            "base_price",
            "tax_rate",
            "is_available_online",
            "is_available_pos",
            "is_featured",
            "is_active",
            "images_count",
            "created_at",
        )
        read_only_fields = fields


class ProductSerializer(serializers.ModelSerializer):
    """
    Produit complet (lecture + création + update).

    - `tenant`   : read_only (injecté depuis request.tenant)
    - `category` : writable + obligatoire, tenant-scoped
    - `slug`     : writable, normalisé via slugify() dans le modèle
    - `sku`      : writable, normalisé UPPER dans validate_sku (bypass validator)
    - `barcode`  : writable, trim dans le modèle
    - `allergens`: liste de codes uniques
    - `images`, `variants`, `branch_availabilities` : read_only (nested)
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    category = TenantScopedCategoryField(required=True)
    # FIX: bypass SKU_VALIDATOR du modèle (si présent un jour) — normalisé ici
    sku = serializers.CharField(max_length=60, required=False, allow_blank=True)
    # FIX: DRF exige `barcode` malgré `blank=True` sur le modèle
    # (quirk lié aux UniqueConstraint conditionnelles).
    barcode = serializers.CharField(max_length=64, required=False, allow_blank=True)
    images = ProductImageListSerializer(many=True, read_only=True)
    variants = ProductVariantReadSerializer(many=True, read_only=True)
    branch_availabilities = BranchProductAvailabilityListSerializer(
        many=True, read_only=True
    )

    class Meta:
        model = Product
        fields = (
            "id",
            "tenant",
            "category",
            "name",
            "slug",
            "sku",
            "barcode",
            "short_description",
            "description",
            "product_type",
            "base_price",
            "tax_rate",
            "preparation_time_minutes",
            "allergens",
            "is_customizable",
            "is_available_online",
            "is_available_pos",
            "is_featured",
            "is_active",
            "images",
            "variants",
            "branch_availabilities",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    # --- Validators métier ---------------------------------------------
    def validate_name(self, value):
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError(
                "Le nom doit contenir au moins une langue."
            )
        valid_langs = {"fr", "ar", "en"}
        invalid = set(value.keys()) - valid_langs
        if invalid:
            raise serializers.ValidationError(
                f"Langues invalides : {', '.join(sorted(invalid))}."
            )
        if not any(v and str(v).strip() for v in value.values()):
            raise serializers.ValidationError(
                "Le nom doit contenir au moins une langue non vide."
            )
        return value

    def validate_sku(self, value):
        if value:
            return value.upper().strip()
        return ""

    def validate_barcode(self, value):
        if value:
            return value.strip()
        return ""

    def validate_allergens(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError("Doit être une liste.")
        cleaned = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise serializers.ValidationError(
                    "Chaque allergène doit être une chaîne non vide."
                )
            cleaned.append(item.strip().lower())
        if len(set(cleaned)) != len(cleaned):
            raise serializers.ValidationError("Les allergènes doivent être uniques.")
        return cleaned

    def validate(self, attrs):
        # Cohérence CUSTOM_CAKE ↔ is_customizable
        product_type = attrs.get(
            "product_type", getattr(self.instance, "product_type", "standard")
        )
        is_customizable = attrs.get(
            "is_customizable", getattr(self.instance, "is_customizable", False)
        )
        if product_type == Product.ProductType.CUSTOM_CAKE and not is_customizable:
            raise serializers.ValidationError(
                {
                    "is_customizable": (
                        "Un produit 'gâteau personnalisable' doit avoir is_customizable=True."
                    )
                }
            )
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return Product.objects.create(tenant=tenant, **validated_data)