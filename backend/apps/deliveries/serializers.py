"""Serializers DeliveryAddress et Delivery."""

from rest_framework import serializers

from apps.branches.models import DeliveryZone
from apps.customers.models import Customer
from apps.orders.models import Order

from .models import Delivery, DeliveryAddress


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped
# ---------------------------------------------------------------------------
def _make_scoped_field(model_getter):
    class ScopedField(serializers.PrimaryKeyRelatedField):
        def __init__(self, **kwargs):
            kwargs.setdefault("queryset", model_getter().none())
            super().__init__(**kwargs)
        def get_queryset(self):
            return model_getter().all()
    return ScopedField


TenantScopedCustomerField = _make_scoped_field(lambda: Customer.objects)
TenantScopedOrderField = _make_scoped_field(lambda: Order.objects)
TenantScopedZoneField = _make_scoped_field(lambda: DeliveryZone.objects)
TenantScopedAddressField = _make_scoped_field(lambda: DeliveryAddress.objects)


# ---------------------------------------------------------------------------
# DeliveryAddress
# ---------------------------------------------------------------------------
class DeliveryAddressListSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryAddress
        fields = (
            "id", "customer", "label", "recipient_name", "recipient_phone",
            "governorate", "city", "is_default", "created_at",
        )
        read_only_fields = fields


class DeliveryAddressSerializer(serializers.ModelSerializer):
    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    customer = TenantScopedCustomerField(
        required=False, allow_null=True, default=None
    )

    class Meta:
        model = DeliveryAddress
        fields = (
            "id", "tenant", "customer", "label",
            "recipient_name", "recipient_phone",
            "governorate", "city", "address_line", "postal_code",
            "latitude", "longitude", "instructions", "is_default",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return DeliveryAddress.objects.create(tenant=tenant, **validated_data)


# ---------------------------------------------------------------------------
# Delivery
# ---------------------------------------------------------------------------
class DeliveryListSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source="order.order_number", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    driver_email = serializers.CharField(
        source="driver.email", read_only=True, default=None
    )

    class Meta:
        model = Delivery
        fields = (
            "id", "order", "order_number", "branch", "branch_code",
            "driver", "driver_email", "status",
            "cod_amount_expected", "cod_amount_collected", "cod_settled",
            "assigned_at", "delivered_at", "created_at",
        )
        read_only_fields = fields


class DeliverySerializer(serializers.ModelSerializer):
    """
    Livraison complète.

    - `tenant`   : read_only (injecté depuis request.tenant)
    - `branch`   : read_only (auto-dérivé de `order.branch`)
    - `order`    : writable + obligatoire (tenant-scoped, order_type=delivery)
    - `status`, timestamps, cod_amount_collected, proof_photo, failure_reason
      → read_only (gérés par actions : assign/pick_up/start/deliver/fail)
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    branch = serializers.PrimaryKeyRelatedField(read_only=True)
    order = TenantScopedOrderField(required=True)
    delivery_zone = TenantScopedZoneField(
        required=False, allow_null=True, default=None
    )
    delivery_address = TenantScopedAddressField(
        required=False, allow_null=True, default=None
    )
    driver = serializers.PrimaryKeyRelatedField(
        queryset=__import__(
            "django.contrib.auth", fromlist=["get_user_model"]
        ).get_user_model().objects.all(),
        required=False, allow_null=True, default=None,
    )

    class Meta:
        model = Delivery
        fields = (
            "id", "tenant", "branch", "order",
            "delivery_zone", "delivery_address", "address_snapshot",
            "driver", "status",
            "cod_amount_expected", "cod_amount_collected", "cod_settled",
            "assigned_at", "picked_up_at", "delivered_at",
            "proof_photo", "failure_reason",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "status",
            "assigned_at", "picked_up_at", "delivered_at",
            "cod_amount_collected", "cod_settled",
            "proof_photo", "failure_reason",
            "created_at", "updated_at",
        )

    def validate(self, attrs):
        order = attrs.get("order") or getattr(self.instance, "order", None)
        if order and order.order_type != "delivery":
            raise serializers.ValidationError(
                {"order": "Seules les commandes de type 'delivery' peuvent avoir une livraison."}
            )
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )

        order = validated_data["order"]
        # Check no existing delivery
        if Delivery.unscoped_objects.filter(order_id=order.pk).exists():
            raise serializers.ValidationError(
                {"order": "Cette commande a déjà une livraison."}
            )

        validated_data["tenant"] = tenant
        validated_data["branch"] = order.branch
        validated_data["status"] = "pending"

        # Auto-set COD expected if not provided
        if "cod_amount_expected" not in self.initial_data:
            validated_data["cod_amount_expected"] = order.grand_total

        return Delivery.objects.create(**validated_data)

    def update(self, instance, validated_data):
        # Ne pas permettre de changer `order` (OneToOne)
        validated_data.pop("order", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance


# ---------------------------------------------------------------------------
# Input serializers pour les actions
# ---------------------------------------------------------------------------
class AssignSerializer(serializers.Serializer):
    """Body de POST /deliveries/{id}/assign/."""
    driver = serializers.PrimaryKeyRelatedField(
        queryset=__import__(
            "django.contrib.auth", fromlist=["get_user_model"]
        ).get_user_model().objects.all(),
        required=True,
    )


class DeliverSerializer(serializers.Serializer):
    """Body de POST /deliveries/{id}/deliver/."""
    cod_amount_collected = serializers.DecimalField(
        max_digits=12, decimal_places=3, required=False, allow_null=True
    )
    proof_photo = serializers.ImageField(required=False, allow_null=True)


class FailSerializer(serializers.Serializer):
    """Body de POST /deliveries/{id}/fail/."""
    failure_reason = serializers.CharField(
        required=True, min_length=1, max_length=1000
    )

    def validate_failure_reason(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("La raison est obligatoire.")
        return value.strip()