"""Serializers Refund — création + lecture + actions."""

from decimal import Decimal

from rest_framework import serializers

from apps.payments.models import Payment

from .models import Refund


# ---------------------------------------------------------------------------
# Champ FK tenant-scoped vers Payment
# ---------------------------------------------------------------------------
class TenantScopedPaymentField(serializers.PrimaryKeyRelatedField):
    """FK vers Payment, ré-évalué à chaque validation (tenant-scoped)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Payment.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Payment.objects.all()


# ---------------------------------------------------------------------------
# List
# ---------------------------------------------------------------------------
class RefundListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    payment_method = serializers.CharField(
        source="payment.payment_method", read_only=True
    )
    payment_amount = serializers.DecimalField(
        source="payment.amount",
        max_digits=12,
        decimal_places=3,
        read_only=True,
    )
    order_number = serializers.CharField(
        source="order.order_number", read_only=True, default=None
    )

    class Meta:
        model = Refund
        fields = (
            "id",
            "payment",
            "payment_method",
            "payment_amount",
            "order",
            "order_number",
            "amount",
            "status",
            "reference",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Détail (read-only complet)
# ---------------------------------------------------------------------------
class RefundSerializer(serializers.ModelSerializer):
    """
    Remboursement complet — 100 % read-only.

    Toute création/transition passe par `RefundService` (qui gère les
    invariants comptables et la machine à états).
    """

    payment_method = serializers.CharField(
        source="payment.payment_method", read_only=True
    )
    payment_amount = serializers.DecimalField(
        source="payment.amount",
        max_digits=12,
        decimal_places=3,
        read_only=True,
    )
    order_number = serializers.CharField(
        source="order.order_number", read_only=True, default=None
    )
    processed_by_email = serializers.CharField(
        source="processed_by.email", read_only=True, default=None
    )

    class Meta:
        model = Refund
        fields = (
            "id",
            "tenant",
            "payment",
            "payment_method",
            "payment_amount",
            "order",
            "order_number",
            "amount",
            "reason",
            "status",
            "reference",
            "processed_by",
            "processed_by_email",
            "processed_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Input : création
# ---------------------------------------------------------------------------
class RefundCreateSerializer(serializers.Serializer):
    """
    Body de POST /refunds/.

    `order` n'est PAS exposé — il est dérivé de `payment.order_id` par
    le service. `amount` est validé contre `payment.amount` et le cumul
    des remboursements existants.
    """

    payment = TenantScopedPaymentField(required=True)
    amount = serializers.DecimalField(
        max_digits=12, decimal_places=3, min_value=Decimal("0.001")
    )
    reason = serializers.CharField(required=True, min_length=1, max_length=2000)
    reference = serializers.CharField(
        required=False, allow_blank=True, max_length=120
    )

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError(
                "Le montant doit être strictement positif."
            )
        return value

    def validate_reason(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError(
                "La raison du remboursement est obligatoire."
            )
        return value.strip()


# ---------------------------------------------------------------------------
# Input : rejet
# ---------------------------------------------------------------------------
class RefundRejectSerializer(serializers.Serializer):
    """Body optionnel de POST /refunds/{id}/reject/."""

    reason = serializers.CharField(
        required=False, allow_blank=True, max_length=1000
    )