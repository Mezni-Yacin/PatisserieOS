"""Serializers Category."""

from rest_framework import serializers

from .models import Category


# ---------------------------------------------------------------------------
# Champ custom : parent tenant-scoped
# ---------------------------------------------------------------------------
class TenantScopedCategoryField(serializers.PrimaryKeyRelatedField):
    """
    Champ FK self vers Category, ré-évalué à chaque validation.

    ⚠️ `PrimaryKeyRelatedField(queryset=Category.objects.all())` évalué
    au chargement du module retourne `qs.none()` (hors contexte tenant).
    On surcharge `get_queryset()` pour relire au moment de la requête.
    """

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Category.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Category.objects.all()


# ---------------------------------------------------------------------------
# Listes
# ---------------------------------------------------------------------------
class CategoryListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    children_count = serializers.IntegerField(
        source="children.count", read_only=True
    )

    class Meta:
        model = Category
        fields = (
            "id",
            "parent",
            "name",
            "slug",
            "sort_order",
            "is_active",
            "children_count",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Détail
# ---------------------------------------------------------------------------
class CategorySerializer(serializers.ModelSerializer):
    """
    Catégorie complète.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `parent` : writable + nullable (validé tenant-scopé)
    - `slug`   : writable, auto-normalisé dans le modèle
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    parent = TenantScopedCategoryField(required=False, allow_null=True)

    class Meta:
        model = Category
        fields = (
            "id",
            "tenant",
            "parent",
            "name",
            "slug",
            "description",
            "image",
            "sort_order",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_name(self, value):
        """Le nom doit contenir au moins une langue (FR/AR/EN)."""
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError(
                "Le nom doit contenir au moins une langue."
            )
        valid_langs = {"fr", "ar", "en"}
        invalid = set(value.keys()) - valid_langs
        if invalid:
            raise serializers.ValidationError(
                f"Langues invalides : {', '.join(sorted(invalid))}. "
                f"Accepté : fr, ar, en."
            )
        if not any(v and str(v).strip() for v in value.values()):
            raise serializers.ValidationError(
                "Le nom doit contenir au moins une langue non vide."
            )
        return value

    def validate_parent(self, value):
        """Le parent ne peut pas être la catégorie elle-même (auto-référence)."""
        if value is not None and self.instance is not None:
            if value.pk == self.instance.pk:
                raise serializers.ValidationError(
                    "Une catégorie ne peut pas être son propre parent."
                )
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return Category.objects.create(tenant=tenant, **validated_data)