"""Serializers Store."""

from rest_framework import serializers

from .models import Store


class StoreListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    class Meta:
        model = Store
        fields = (
            "id",
            "name",
            "logo",
            "is_published",
            "accepts_online_orders",
            "created_at",
        )
        read_only_fields = fields


class StoreSerializer(serializers.ModelSerializer):
    """
    Boutique complète (1 par tenant).

    `tenant` et `is_published` sont read_only :
      - `tenant` injecté depuis request.tenant
      - `is_published` géré via les actions `publish` / `unpublish`
    """

    # FIX: read_only=True → DRF ne demande JAMAIS ce champ en input
    tenant = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = Store
        fields = (
            "id",
            "tenant",
            "name",
            "tagline",
            "description",
            "logo",
            "cover_image",
            "primary_color",
            "secondary_color",
            "contact_email",
            "contact_phone",
            "whatsapp_number",
            "facebook_url",
            "instagram_url",
            "accepts_online_orders",
            "accepts_custom_cakes",
            "min_custom_cake_lead_hours",
            "is_published",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "is_published",  # géré via publish/unpublish
            "created_at",
            "updated_at",
        )

    def create(self, validated_data):
        # Injecte le tenant depuis request.tenant
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return Store.objects.create(tenant=tenant, **validated_data)