"""ViewSets Refund — CRUD partiel + actions workflow."""

from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess
from apps.core.exceptions import RefundError

from .models import Refund
from .serializers import (
    RefundCreateSerializer,
    RefundListSerializer,
    RefundRejectSerializer,
    RefundSerializer,
)
from .services import RefundService


class RefundViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """
    /api/v1/finance/refunds/

    - `list`/`retrieve` : remboursements du tenant
    - `create` : créer un remboursement (PENDING) via RefundService
    - `approve` : PENDING → APPROVED
    - `complete` : APPROVED (ou PENDING → auto) → COMPLETED via RefundService
    - `reject` : PENDING/APPROVED → REJECTED via RefundService
    - `PATCH`/`DELETE` : ❌ 405 (immuable après création)
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = (
        "reason",
        "reference",
        "payment__provider_reference",
        "order__order_number",
    )
    filterset_fields = ("status", "payment", "order")
    ordering_fields = ("created_at", "amount")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "refunds.view",
            "retrieve": "refunds.view",
            "create": "refunds.approve",
            "approve": "refunds.approve",
            "complete": "refunds.process",
            "reject": "refunds.approve",
        }
        return mapping.get(self.action, "refunds.view")

    def get_serializer_class(self):
        if self.action == "list":
            return RefundListSerializer
        if self.action == "create":
            return RefundCreateSerializer
        if self.action == "reject":
            return RefundRejectSerializer
        return RefundSerializer

    def get_queryset(self):
        return Refund.objects.select_related(
            "payment", "order", "processed_by"
        ).all()

    # ------------------------------------------------------------------ #
    #  create (via service)
    # ------------------------------------------------------------------ #
    def create(self, request, *args, **kwargs):
        """POST /api/v1/finance/refunds/ — crée un remboursement PENDING."""
        serializer = RefundCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            refund = RefundService.create_refund(
                payment=data["payment"],
                amount=data["amount"],
                reason=data["reason"],
                reference=data.get("reference", ""),
            )
        except RefundError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            RefundSerializer(refund, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    # ------------------------------------------------------------------ #
    #  approve
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """POST /api/v1/finance/refunds/{id}/approve/ — PENDING → APPROVED."""
        refund = self.get_object()
        if refund.status != Refund.Status.PENDING:
            return Response(
                {
                    "error": (
                        f"Impossible d'approuver un remboursement "
                        f"en statut '{refund.status}'."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            refund.transition_to("approved", processed_by=request.user)
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            RefundSerializer(refund, context={"request": request}).data
        )

    # ------------------------------------------------------------------ #
    #  complete (via service)
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        """
        POST /api/v1/finance/refunds/{id}/complete/

        PENDING ou APPROVED → COMPLETED via RefundService (verrou + cumul).
        """
        refund = self.get_object()
        try:
            refund = RefundService.process_refund(
                refund, processed_by=request.user
            )
        except RefundError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            RefundSerializer(refund, context={"request": request}).data
        )

    # ------------------------------------------------------------------ #
    #  reject (via service)
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        """POST /api/v1/finance/refunds/{id}/reject/"""
        refund = self.get_object()
        serializer = RefundRejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.get("reason", "")

        try:
            refund = RefundService.reject_refund(
                refund, processed_by=request.user, reason=reason
            )
        except RefundError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            RefundSerializer(refund, context={"request": request}).data
        )