"""Serializers Branch & DeliveryZone."""

from rest_framework import serializers

from .models import Branch, DeliveryZone


# ---------------------------------------------------------------------------
# Champ custom : Branch tenant-scoped
# ---------------------------------------------------------------------------
class TenantScopedBranchField(serializers.PrimaryKeyRelatedField):
    """
    Champ FK vers Branch qui ré-évalue `Branch.objects.all()` à CHAQUE
    validation.

    ⚠️ Pourquoi : `Branch.objects.all()` évalué une seule fois au chargement
    du module (sans contexte tenant) retourne `qs.none()` et reste figé →
    toute création échouerait avec "invalid pk".

    En surchargeant `get_queryset()`, on relit `Branch.objects.all()` au
    moment de la requête HTTP (le `TenantMiddleware` a injecté le tenant).
    """

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Branch.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Branch.objects.all()


# ---------------------------------------------------------------------------
# DeliveryZone
# ---------------------------------------------------------------------------
class DeliveryZoneListSerializer(serializers.ModelSerializer):
    branch_code = serializers.CharField(source="branch.code", read_only=True)

    class Meta:
        model = DeliveryZone
        fields = (
            "id",
            "branch",
            "branch_code",
            "name",
            "governorate",
            "delivery_fee",
            "estimated_minutes",
            "is_active",
        )
        read_only_fields = fields


class DeliveryZoneSerializer(serializers.ModelSerializer):
    """
    Zone de livraison.

    `tenant`  : read_only (injecté depuis request.tenant)
    `branch`  : writable + obligatoire (validation via queryset tenant-scopé)
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    branch = TenantScopedBranchField(required=True, allow_null=False)

    class Meta:
        model = DeliveryZone
        fields = (
            "id",
            "tenant",
            "branch",
            "name",
            "governorate",
            "delivery_fee",
            "free_delivery_threshold",
            "min_order_amount",
            "estimated_minutes",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate(self, attrs):
        # Cohérence seuil gratuité / min_order (défense en profondeur)
        free_threshold = attrs.get(
            "free_delivery_threshold",
            getattr(self.instance, "free_delivery_threshold", None),
        )
        min_order = attrs.get(
            "min_order_amount",
            getattr(self.instance, "min_order_amount", 0),
        )
        delivery_fee = attrs.get(
            "delivery_fee",
            getattr(self.instance, "delivery_fee", 0),
        )

        if free_threshold is not None:
            if free_threshold < delivery_fee:
                raise serializers.ValidationError(
                    {
                        "free_delivery_threshold": (
                            "Le seuil de gratuité doit être ≥ aux frais de livraison."
                        )
                    }
                )
            if min_order > free_threshold:
                raise serializers.ValidationError(
                    {
                        "min_order_amount": (
                            "Le montant minimum ne peut pas dépasser le seuil de gratuité."
                        )
                    }
                )
        return attrs


# ---------------------------------------------------------------------------
# Branch
# ---------------------------------------------------------------------------
class BranchListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    class Meta:
        model = Branch
        fields = (
            "id",
            "code",
            "name",
            "governorate",
            "city",
            "is_main",
            "is_active",
            "supports_pickup",
            "supports_delivery",
            "supports_pos",
        )
        read_only_fields = fields


class BranchSerializer(serializers.ModelSerializer):
    """
    Succursale complète.

    `tenant` est read_only (injecté depuis request.tenant dans create()).
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = Branch
        fields = (
            "id",
            "tenant",
            "code",
            "name",
            "phone",
            "whatsapp_number",
            "email",
            "governorate",
            "city",
            "address_line",
            "postal_code",
            "latitude",
            "longitude",
            "opening_hours",
            "is_main",
            "supports_pickup",
            "supports_delivery",
            "supports_pos",
            "is_active",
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
        return Branch.objects.create(tenant=tenant, **validated_data)