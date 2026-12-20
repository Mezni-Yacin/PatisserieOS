"""Serializers Supplier."""

from rest_framework import serializers

from .models import Supplier, TunisianGovernorate


class SupplierListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    class Meta:
        model = Supplier
        fields = (
            "id", "name", "contact_name", "phone", "email",
            "governorate", "payment_terms_days", "is_active", "created_at",
        )
        read_only_fields = fields


class SupplierSerializer(serializers.ModelSerializer):
    """
    Fournisseur complet.

    - `tenant` : read_only (injecté depuis request.tenant)
    - Champs optionnels (`blank=True` sur modèle) → déclarés explicitement
      pour éviter le quirk DRF `required` (déjà vu sur `Customer.email` /
      `Product.barcode`).
    - `tax_id` : bypass `TUNISIAN_MF_VALIDATOR` dans DRF — re-validé par
      `full_clean()` dans `save()`. Le client envoie des formats tolérants
      (courts, majuscules/minuscules), le modèle normalise UPPER.
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    contact_name = serializers.CharField(
        max_length=120, required=False, allow_blank=True
    )
    email = serializers.EmailField(required=False, allow_blank=True)
    tax_id = serializers.CharField(
        max_length=50, required=False, allow_blank=True
    )
    governorate = serializers.ChoiceField(
        choices=TunisianGovernorate.choices,
        required=False,
        allow_blank=True,
    )
    address = serializers.CharField(
        max_length=500, required=False, allow_blank=True
    )
    notes = serializers.CharField(
        max_length=2000, required=False, allow_blank=True
    )

    class Meta:
        model = Supplier
        fields = (
            "id", "tenant", "name", "contact_name", "email", "phone",
            "tax_id", "governorate", "address", "payment_terms_days",
            "notes", "is_active", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_name(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Le nom est obligatoire.")
        return value.strip()

    def validate_phone(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Le téléphone est obligatoire.")
        return value.strip()

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return Supplier.objects.create(tenant=tenant, **validated_data)