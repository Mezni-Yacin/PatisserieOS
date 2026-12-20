"""ViewSets Payment — read-only + action mark-paid."""

from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess
from apps.core.exceptions import PaymentError

from .models import Payment
from .serializers import (
    PaymentListSerializer,
    PaymentMarkPaidSerializer,
    PaymentSerializer,
)
from .services import PaymentService


class PaymentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    /api/v1/finance/payments/

    - `list`/`retrieve` : paiements du tenant courant
    - `mark-paid` : transition PENDING/AUTHORIZED → PAID (admin)
    - `POST`/`PATCH`/`DELETE` sur /payments/ : ❌ 405 (read-only)

    Toute création passe par `PaymentService.record_payment()` (webhooks,
    POS, subscriptions) — pas par l'API publique.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = (
        "provider_reference",
        "idempotency_key",
        "order__order_number",
    )
    filterset_fields = (
        "status",
        "payment_method",
        "provider",
        "currency",
        "order",
    )
    ordering_fields = ("created_at", "amount", "paid_at")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "payments.view",
            "retrieve": "payments.view",
            "mark_paid": "payments.create",
        }
        return mapping.get(self.action, "payments.view")

    def get_serializer_class(self):
        if self.action == "list":
            return PaymentListSerializer
        if self.action == "mark_paid":
            return PaymentMarkPaidSerializer
        return PaymentSerializer

    def get_queryset(self):
        return Payment.objects.select_related(
            "order", "pos_sale", "subscription"
        ).all()

    # ------------------------------------------------------------------ #
    #  Actions
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"], url_path="mark-paid")
    def mark_paid(self, request, pk=None):
        """POST /api/v1/finance/payments/{id}/mark-paid/"""
        payment = self.get_object()

        serializer = PaymentMarkPaidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        paid_at = serializer.validated_data.get("paid_at")

        try:
            payment = PaymentService.mark_paid(payment, paid_at=paid_at)
        except PaymentError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            PaymentSerializer(payment, context={"request": request}).data
        )