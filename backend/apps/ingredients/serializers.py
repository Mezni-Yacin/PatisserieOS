"""Serializers Ingredient."""

from rest_framework import serializers

from .models import Ingredient


class IngredientListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    class Meta:
        model = Ingredient
        fields = (
            "id",
            "sku",
            "name",
            "unit",
            "average_unit_cost",
            "is_active",
            "created_at",
        )
        read_only_fields = fields


class IngredientSerializer(serializers.ModelSerializer):
    """
    Ingrédient complet.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `sku`    : champ explicitement déclaré → bypass `SKU_VALIDATOR` du modèle.
                 Normalisé en UPPER dans `validate_sku()`, puis re-validé
                 par `full_clean()` dans `save()`.
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    # FIX: déclaration explicite → DRF n'hérite PAS des validators du modèle
    # (SKU_VALIDATOR exige UPPER, mais on normalise dans validate_sku).
    sku = serializers.CharField(max_length=50)

    class Meta:
        model = Ingredient
        fields = (
            "id",
            "tenant",
            "sku",
            "name",
            "unit",
            "average_unit_cost",
            "allergen_info",
            "shelf_life_days",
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

    def validate_sku(self, value):
        """SKU normalisé UPPER + strip AVANT full_clean() du modèle."""
        if not value or not value.strip():
            raise serializers.ValidationError("Le SKU est obligatoire.")
        return value.upper().strip()

    def validate_allergen_info(self, value):
        """Liste de codes allergènes uniques, non vides."""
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
            raise serializers.ValidationError(
                "Les allergènes doivent être uniques."
            )
        return cleaned

    def validate_shelf_life_days(self, value):
        if value is not None and value < 1:
            raise serializers.ValidationError(
                "La durée de conservation doit être au moins 1 jour."
            )
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return Ingredient.objects.create(tenant=tenant, **validated_data)