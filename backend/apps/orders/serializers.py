"""Serializers Order, OrderStatusHistory."""

from rest_framework import serializers

from apps.order_items.models import OrderItem

from .models import Order, OrderStatusHistory


# ---------------------------------------------------------------------------
# Read-only nested
# ---------------------------------------------------------------------------
class OrderItemReadSerializer(serializers.ModelSerializer):
    """Ligne de commande (read-only — créée par le service)."""

    class Meta:
        model = OrderItem
        fields = (
            "id",
            "product",
            "variant",
            "product_name_snapshot",
            "variant_name_snapshot",
            "quantity",
            "unit_price",
            "customization_price",
            "tax_rate",
            "line_total",
            "customization_data",
            "custom_message",
            "custom_image",
        )
        read_only_fields = fields


class OrderStatusHistoryReadSerializer(serializers.ModelSerializer):
    """Entrée du journal de statut (read-only — créée par le service)."""

    changed_by_email = serializers.CharField(
        source="changed_by.email", read_only=True, default=None
    )

    class Meta:
        model = OrderStatusHistory
        fields = (
            "id",
            "from_status",
            "to_status",
            "changed_by",
            "changed_by_email",
            "comment",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# List
# ---------------------------------------------------------------------------
class OrderListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    customer_email = serializers.CharField(
        source="customer.email", read_only=True, default=""
    )
    customer_phone = serializers.CharField(
        source="customer.phone", read_only=True
    )
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    items_count = serializers.IntegerField(source="items.count", read_only=True)

    class Meta:
        model = Order
        fields = (
            "id",
            "order_number",
            "customer",
            "customer_email",
            "customer_phone",
            "branch",
            "branch_code",
            "source",
            "order_type",
            "status",
            "payment_status",
            "grand_total",
            "scheduled_for",
            "items_count",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Détail (read-only complet)
# ---------------------------------------------------------------------------
class OrderSerializer(serializers.ModelSerializer):
    """
    Commande complète — 100 % read-only.

    Toute création/modification passe par `OrderService` (invariants
    comptables + machine à états). Le serializer n'est jamais utilisé
    en écriture.
    """

    items = OrderItemReadSerializer(many=True, read_only=True)
    status_history = OrderStatusHistoryReadSerializer(many=True, read_only=True)
    customer_email = serializers.CharField(
        source="customer.email", read_only=True, default=""
    )
    branch_code = serializers.CharField(source="branch.code", read_only=True)

    class Meta:
        model = Order
        fields = (
            "id",
            "order_number",
            "tenant",
            "branch",
            "branch_code",
            "customer",
            "customer_email",
            "coupon",
            "source",
            "order_type",
            "status",
            "payment_status",
            "subtotal",
            "discount_total",
            "delivery_fee",
            "tax_total",
            "fiscal_stamp_amount",
            "grand_total",
            "deposit_required",
            "deposit_paid",
            "scheduled_for",
            "customer_notes",
            "internal_notes",
            "items",
            "status_history",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Input serializers (actions)
# ---------------------------------------------------------------------------
class OrderCreateFromCartSerializer(serializers.Serializer):
    """Body de POST /orders/from-cart/."""

    cart_id = serializers.UUIDField()
    source = serializers.ChoiceField(choices=Order.Source.choices)
    order_type = serializers.ChoiceField(choices=Order.OrderType.choices)
    scheduled_for = serializers.DateTimeField(required=False, allow_null=True)
    customer_notes = serializers.CharField(
        required=False, allow_blank=True, max_length=2000
    )
    internal_notes = serializers.CharField(
        required=False, allow_blank=True, max_length=2000
    )
    idempotency_key = serializers.CharField(
        required=False, allow_blank=True, max_length=100
    )


class OrderCancelSerializer(serializers.Serializer):
    """Body de POST /orders/{id}/cancel/."""

    reason = serializers.CharField(
        required=True, min_length=1, max_length=1000
    )

    def validate_reason(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError(
                "Le motif d'annulation est obligatoire."
            )
        return value.strip()