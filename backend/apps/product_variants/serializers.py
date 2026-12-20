"""Serializers ProductVariant."""

from rest_framework import serializers

from apps.products.models import Product

from .models import ProductVariant


# ---------------------------------------------------------------------------
# Champ FK tenant-scoped
# ---------------------------------------------------------------------------
class TenantScopedProductField(serializers.PrimaryKeyRelatedField):
    """FK vers Product, ré-évalué à chaque validation (tenant-scoped)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Product.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Product.objects.all()


# ---------------------------------------------------------------------------
# Listes
# ---------------------------------------------------------------------------
class ProductVariantListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    product_slug = serializers.CharField(source="product.slug", read_only=True)

    class Meta:
        model = ProductVariant
        fields = (
            "id",
            "product",
            "product_slug",
            "sku",
            "name",
            "price",
            "cost_price",
            "is_default",
            "is_active",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Détail / CRUD
# ---------------------------------------------------------------------------
class ProductVariantSerializer(serializers.ModelSerializer):
    """
    Variante complète.

    - `tenant`  : read_only (injecté depuis request.tenant)
    - `product` : writable + obligatoire, tenant-scoped
    - `sku`     : writable, normalisé UPPER dans validate_sku (bypass validator)
    - `barcode` : writable, explicit required=False (DRF quirk)
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    product = TenantScopedProductField(required=True)
    # FIX: bypass VARIANT_SKU_VALIDATOR du modèle (normalisé ici)
    sku = serializers.CharField(max_length=60)
    # FIX: DRF exige `barcode` malgré `blank=True` sur le modèle
    barcode = serializers.CharField(max_length=64, required=False, allow_blank=True)

    class Meta:
        model = ProductVariant
        fields = (
            "id",
            "tenant",
            "product",
            "name",
            "sku",
            "barcode",
            "price",
            "cost_price",
            "weight_grams",
            "servings",
            "is_default",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        extra_kwargs = {
            "weight_grams": {"required": False, "allow_null": True},
            "servings": {"required": False, "allow_null": True},
        }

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
        if not value or not value.strip():
            raise serializers.ValidationError("Le SKU est obligatoire.")
        return value.upper().strip()

    def validate_barcode(self, value):
        if value:
            return value.strip()
        return ""

    def validate(self, attrs):
        # Cohérence is_default ↔ is_active
        is_default = attrs.get(
            "is_default", getattr(self.instance, "is_default", False)
        )
        is_active = attrs.get(
            "is_active", getattr(self.instance, "is_active", True)
        )
        if is_default and not is_active:
            raise serializers.ValidationError(
                {"is_active": "Une variante par défaut doit être active."}
            )

        # Cohérence price=0 + cost_price>0
        price = attrs.get("price", getattr(self.instance, "price", None))
        cost_price = attrs.get(
            "cost_price", getattr(self.instance, "cost_price", None)
        )
        if price == 0 and cost_price and cost_price > 0:
            raise serializers.ValidationError(
                {"price": "Un prix de vente nul avec un coût positif est incohérent."}
            )

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return ProductVariant.objects.create(tenant=tenant, **validated_data)