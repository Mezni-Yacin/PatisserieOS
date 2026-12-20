"""Serializers Promotion."""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.categories.models import Category
from apps.products.models import Product

from .models import Promotion

User = get_user_model()


# ---------------------------------------------------------------------------
# Champs FK/M2M tenant-scoped
#
# FIX: les PK sont des UUID. On force `pk_field=UUIDField()` pour que la
# représentation dans `resp.data` (tests Python) soit une `str` et pas un
# objet `UUID(...)`. Cf. bug identique corrigé sur apps.production.
# ---------------------------------------------------------------------------
def _make_scoped_field(model_getter):
    class ScopedField(serializers.PrimaryKeyRelatedField):
        def __init__(self, **kwargs):
            kwargs.setdefault("queryset", model_getter().none())
            kwargs.setdefault("pk_field", serializers.UUIDField())
            super().__init__(**kwargs)

        def get_queryset(self):
            return model_getter().all()

    return ScopedField


TenantScopedCategoryField = _make_scoped_field(lambda: Category.objects)
TenantScopedProductField = _make_scoped_field(lambda: Product.objects)


# ---------------------------------------------------------------------------
# Promotion — lecture (list)
# ---------------------------------------------------------------------------
class PromotionListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listings (sans description)."""

    is_currently_active = serializers.BooleanField(read_only=True)

    applicable_categories = serializers.PrimaryKeyRelatedField(
        many=True, read_only=True, pk_field=serializers.UUIDField()
    )
    applicable_products = serializers.PrimaryKeyRelatedField(
        many=True, read_only=True, pk_field=serializers.UUIDField()
    )

    class Meta:
        model = Promotion
        fields = (
            "id", "name",
            "discount_type", "discount_value", "min_order_amount",
            "starts_at", "ends_at",
            "applicable_categories", "applicable_products",
            "is_active", "is_currently_active",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Promotion — CRUD complet
# ---------------------------------------------------------------------------
class PromotionSerializer(serializers.ModelSerializer):
    """
    Promotion.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `applicable_categories` / `applicable_products` : M2M optionnels,
      mais **au moins un des deux** doit être renseigné (validé dans
      `validate()`).
    - La validation cross-tenant des M2M est assurée par les signaux
      `m2m_changed` du modèle (`_validate_promotion_*_tenant`).
    - `ends_at > starts_at`, `discount_value > 0`, `percentage <= 100` et
      `fixed_amount <= min_order_amount` sont validés par le modèle via
      `full_clean()` dans `save()`.
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    applicable_categories = TenantScopedCategoryField(
        many=True, required=False, allow_empty=True,
    )
    applicable_products = TenantScopedProductField(
        many=True, required=False, allow_empty=True,
    )

    class Meta:
        model = Promotion
        fields = (
            "id", "tenant", "name", "description",
            "discount_type", "discount_value", "min_order_amount",
            "starts_at", "ends_at",
            "applicable_categories", "applicable_products",
            "is_active",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        # FIX: `allow_blank` n'est pas valide sur un JSONField
        # (champ non-texte). On utilise `required=False` uniquement ;
        # le champ modèle `description` a déjà `blank=True` et `default=dict`,
        # donc `null`/absent → `{}`.
        extra_kwargs = {
            "description": {"required": False},
        }

    # ------------------------------------------------------------------ #
    # Validation des champs
    # ------------------------------------------------------------------ #
    def validate_name(self, value):
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError(
                "Le nom doit contenir au moins une langue."
            )
        return value

    def validate_description(self, value):
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "La description doit être un objet JSON."
            )
        return value

    # ------------------------------------------------------------------ #
    # Validation cross-field : au moins une cible
    # ------------------------------------------------------------------ #
    def validate(self, attrs):
        instance = getattr(self, "instance", None)

        # Calcule l'état final des cibles (create ou update)
        if instance is None:
            cats = attrs.get("applicable_categories") or []
            prods = attrs.get("applicable_products") or []
        else:
            cats = attrs.get("applicable_categories")
            if cats is None:
                cats = list(instance.applicable_categories.all())
            prods = attrs.get("applicable_products")
            if prods is None:
                prods = list(instance.applicable_products.all())

        if not cats and not prods:
            raise serializers.ValidationError(
                {
                    "non_field_errors": [
                        "Une promotion doit cibler au moins une catégorie "
                        "ou un produit."
                    ]
                }
            )

        return attrs

    # ------------------------------------------------------------------ #
    # Création : injecte le tenant depuis request.tenant
    # ------------------------------------------------------------------ #
    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        validated_data["tenant"] = tenant
        return super().create(validated_data)