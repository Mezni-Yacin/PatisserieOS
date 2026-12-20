"""Serializers Customer."""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import Customer

User = get_user_model()


class CustomerListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    class Meta:
        model = Customer
        fields = (
            "id",
            "first_name",
            "last_name",
            "phone",
            "email",
            "orders_count",
            "total_spent",
            "is_active",
            "created_at",
        )
        read_only_fields = fields


class CustomerSerializer(serializers.ModelSerializer):
    """
    Fiche client complète.

    - `tenant`      : read_only (injecté depuis request.tenant)
    - `user`        : writable, FK vers User (non tenant-aware)
    - `email`       : explicit required=False (DRF quirk avec UniqueConstraint)
    - `orders_count`, `total_spent` : read_only (cache dénormalisé)

    ⚠️ Pas de `user_email` / `user_full_name` exposés — le client peut
    fetch `/crm/users/{uuid}/` séparément (déjà tenant-scoped).
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=False,
        allow_null=True,
    )
    # FIX: DRF exige `email` malgré `blank=True` sur le modèle
    # (quirk lié aux UniqueConstraint conditionnelles).
    email = serializers.EmailField(required=False, allow_blank=True)

    class Meta:
        model = Customer
        fields = (
            "id",
            "tenant",
            "user",
            "first_name",
            "last_name",
            "email",
            "phone",
            "birth_date",
            "tax_id",
            "orders_count",
            "total_spent",
            "accepts_marketing",
            "notes",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "orders_count",
            "total_spent",
            "created_at",
            "updated_at",
        )

    def validate_user(self, value):
        """Le user lié doit être actif."""
        if value is not None and not value.is_active:
            raise serializers.ValidationError("L'utilisateur lié est inactif.")
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return Customer.objects.create(tenant=tenant, **validated_data)