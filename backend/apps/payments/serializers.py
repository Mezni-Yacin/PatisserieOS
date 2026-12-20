"""Serializers Payment — read-only + action mark-paid.

Les Payment sont créés exclusivement par PaymentService.record_payment()
(webhooks PSP, POS Service, Subscription Service). Aucune création directe
via POST n'est exposée pour préserver :
  - L'idempotence webhook
  - La mise à jour atomique de Order.payment_status
  - La cohérence comptable (cumul PAID ≤ grand_total)
"""

from rest_framework import serializers

from .models import Payment


class PaymentListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    source_type = serializers.SerializerMethodField()
    source_id = serializers.SerializerMethodField()
    order_number = serializers.CharField(
        source="order.order_number", read_only=True, default=None
    )

    class Meta:
        model = Payment
        fields = (
            "id",
            "source_type",
            "source_id",
            "order",
            "order_number",
            "payment_method",
            "provider",
            "amount",
            "currency",
            "status",
            "paid_at",
            "created_at",
        )
        read_only_fields = fields

    def get_source_type(self, obj):
        if obj.order_id:
            return "order"
        if obj.pos_sale_id:
            return "pos_sale"
        if obj.subscription_id:
            return "subscription"
        return None

    def get_source_id(self, obj):
        if obj.order_id:
            return str(obj.order_id)
        if obj.pos_sale_id:
            return str(obj.pos_sale_id)
        if obj.subscription_id:
            return str(obj.subscription_id)
        return None


class PaymentSerializer(serializers.ModelSerializer):
    """
    Paiement complet — 100 % read-only.

    Toute création/modification passe par `PaymentService`. Le serializer
    est utilisé uniquement en lecture (list + retrieve + mark-paid output).
    """

    source_type = serializers.SerializerMethodField()
    source_id = serializers.SerializerMethodField()
    order_number = serializers.CharField(
        source="order.order_number", read_only=True, default=None
    )

    class Meta:
        model = Payment
        fields = (
            "id",
            "tenant",
            "source_type",
            "source_id",
            "order",
            "order_number",
            "pos_sale",
            "subscription",
            "payment_method",
            "provider",
            "provider_reference",
            "amount",
            "currency",
            "status",
            "paid_at",
            "raw_metadata",
            "idempotency_key",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_source_type(self, obj):
        if obj.order_id:
            return "order"
        if obj.pos_sale_id:
            return "pos_sale"
        if obj.subscription_id:
            return "subscription"
        return None

    def get_source_id(self, obj):
        if obj.order_id:
            return str(obj.order_id)
        if obj.pos_sale_id:
            return str(obj.pos_sale_id)
        if obj.subscription_id:
            return str(obj.subscription_id)
        return None


class PaymentMarkPaidSerializer(serializers.Serializer):
    """Body optionnel de POST /payments/{id}/mark-paid/."""

    paid_at = serializers.DateTimeField(required=False, allow_null=True)