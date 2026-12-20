"""Serializers Customization, CustomizationOption, ProductCustomization."""

from rest_framework import serializers

from apps.products.models import Product

from .models import Customization, CustomizationOption, ProductCustomization


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped
# ---------------------------------------------------------------------------
class TenantScopedCustomizationField(serializers.PrimaryKeyRelatedField):
    """FK vers Customization, ré-évalué à chaque validation (tenant-scoped)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Customization.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Customization.objects.all()


class TenantScopedProductField(serializers.PrimaryKeyRelatedField):
    """FK vers Product, ré-évalué à chaque validation (tenant-scoped)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Product.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Product.objects.all()


# ---------------------------------------------------------------------------
# Customization
# ---------------------------------------------------------------------------
class CustomizationListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    options_count = serializers.IntegerField(
        source="options.count", read_only=True
    )

    class Meta:
        model = Customization
        fields = (
            "id",
            "name",
            "input_type",
            "is_required",
            "max_selections",
            "sort_order",
            "is_active",
            "options_count",
            "created_at",
        )
        read_only_fields = fields


class CustomizationSerializer(serializers.ModelSerializer):
    """
    Groupe de personnalisation complet.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `input_type` ↔ `max_selections` : validés ensemble
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = Customization
        fields = (
            "id",
            "tenant",
            "name",
            "input_type",
            "is_required",
            "max_selections",
            "sort_order",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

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

    def validate(self, attrs):
        input_type = attrs.get(
            "input_type", getattr(self.instance, "input_type", "single_choice")
        )
        max_selections = attrs.get(
            "max_selections", getattr(self.instance, "max_selections", 1)
        )
        is_required = attrs.get(
            "is_required", getattr(self.instance, "is_required", False)
        )

        # Cohérence input_type ↔ max_selections
        if input_type == Customization.InputType.SINGLE_CHOICE:
            if max_selections != 1:
                raise serializers.ValidationError(
                    {"max_selections": "Un groupe 'choix unique' doit avoir max_selections=1."}
                )
        elif input_type == Customization.InputType.MULTI_CHOICE:
            if max_selections < 2:
                raise serializers.ValidationError(
                    {"max_selections": "Un groupe 'choix multiple' doit avoir max_selections≥2."}
                )
        elif input_type in (
            Customization.InputType.TEXT,
            Customization.InputType.IMAGE_UPLOAD,
        ):
            if max_selections != 1:
                raise serializers.ValidationError(
                    {"max_selections": "Un groupe 'texte/upload' doit avoir max_selections=1."}
                )

        # is_required → max_selections >= 1
        if is_required and max_selections < 1:
            raise serializers.ValidationError(
                {"max_selections": "Un groupe obligatoire doit avoir max_selections≥1."}
            )

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return Customization.objects.create(tenant=tenant, **validated_data)


# ---------------------------------------------------------------------------
# CustomizationOption
# ---------------------------------------------------------------------------
class CustomizationOptionListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    customization_name = serializers.JSONField(
        source="customization.name", read_only=True
    )

    class Meta:
        model = CustomizationOption
        fields = (
            "id",
            "customization",
            "customization_name",
            "name",
            "extra_price",
            "is_default",
            "is_active",
            "sort_order",
        )
        read_only_fields = fields


class CustomizationOptionSerializer(serializers.ModelSerializer):
    """
    Option d'un groupe de personnalisation.

    - `tenant`        : read_only (injecté depuis request.tenant)
    - `customization` : writable + obligatoire, tenant-scoped
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    customization = TenantScopedCustomizationField(required=True)

    class Meta:
        model = CustomizationOption
        fields = (
            "id",
            "tenant",
            "customization",
            "name",
            "extra_price",
            "is_default",
            "is_active",
            "sort_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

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
        return value

    def validate(self, attrs):
        # is_default → is_active
        is_default = attrs.get(
            "is_default", getattr(self.instance, "is_default", False)
        )
        is_active = attrs.get(
            "is_active", getattr(self.instance, "is_active", True)
        )
        if is_default and not is_active:
            raise serializers.ValidationError(
                {"is_active": "Une option par défaut doit être active."}
            )

        # Cohérence avec le type du groupe
        customization = attrs.get(
            "customization", getattr(self.instance, "customization", None)
        )
        if customization is not None:
            if customization.input_type in (
                Customization.InputType.TEXT,
                Customization.InputType.IMAGE_UPLOAD,
            ):
                raise serializers.ValidationError(
                    {
                        "customization": (
                            "Un groupe 'texte/upload' ne peut pas avoir d'options de choix."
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
        return CustomizationOption.objects.create(tenant=tenant, **validated_data)


# ---------------------------------------------------------------------------
# ProductCustomization
# ---------------------------------------------------------------------------
class ProductCustomizationListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    product_slug = serializers.CharField(source="product.slug", read_only=True)
    customization_name = serializers.JSONField(
        source="customization.name", read_only=True
    )

    class Meta:
        model = ProductCustomization
        fields = (
            "id",
            "product",
            "product_slug",
            "customization",
            "customization_name",
            "sort_order",
        )
        read_only_fields = fields


class ProductCustomizationSerializer(serializers.ModelSerializer):
    """
    Liaison Produit ↔ Groupe de personnalisation.

    - `tenant`        : read_only (injecté depuis request.tenant)
    - `product`       : writable + obligatoire, tenant-scoped
    - `customization` : writable + obligatoire, tenant-scoped
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    product = TenantScopedProductField(required=True)
    customization = TenantScopedCustomizationField(required=True)

    class Meta:
        model = ProductCustomization
        fields = (
            "id",
            "tenant",
            "product",
            "customization",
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
        return ProductCustomization.objects.create(tenant=tenant, **validated_data)