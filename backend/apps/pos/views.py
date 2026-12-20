"""ViewSets POSSale et POSSaleItem."""

from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import POSSale, POSSaleItem
from .serializers import (
    POSSaleItemListSerializer,
    POSSaleItemSerializer,
    POSSaleListSerializer,
    POSSaleSerializer,
    RefundSaleSerializer,
    VoidSaleSerializer,
)


# ---------------------------------------------------------------------------
# POSSale
# ---------------------------------------------------------------------------
class POSSaleViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    /api/v1/sales/pos-sales/

    - `list`/`retrieve` : ventes du tenant
    - `void` : COMPLETED → VOIDED (annulation avant impact comptable)
    - `refund` : COMPLETED → REFUNDED
    - `POST`/`PATCH`/`DELETE` directs : ❌ 405 (création via POSService)
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = (
        "sale_number", "cashier__email", "customer__phone",
    )
    filterset_fields = (
        "status", "payment_method", "cash_session", "cashier", "branch",
    )
    ordering_fields = ("created_at", "grand_total")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "pos.view",
            "retrieve": "pos.view",
            "void": "pos.void",
            "refund": "pos.refund",
        }
        return mapping.get(self.action, "pos.view")

    def get_serializer_class(self):
        if self.action == "list":
            return POSSaleListSerializer
        if self.action == "void":
            return VoidSaleSerializer
        if self.action == "refund":
            return RefundSaleSerializer
        return POSSaleSerializer

    def get_queryset(self):
        return POSSale.objects.select_related(
            "branch", "cash_session", "cashier", "customer"
        ).prefetch_related("items")

    # ------------------------------------------------------------------ #
    #  Actions
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        """POST /api/v1/sales/pos-sales/{id}/void/"""
        sale = self.get_object()
        serializer = VoidSaleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if sale.status != POSSale.Status.COMPLETED:
            return Response(
                {
                    "error": (
                        f"Impossible d'annuler une vente en statut "
                        f"'{sale.status}'."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            sale.transition_to("voided")
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            POSSaleSerializer(sale, context={"request": request}).data
        )

    @action(detail=True, methods=["post"])
    def refund(self, request, pk=None):
        """POST /api/v1/sales/pos-sales/{id}/refund/"""
        sale = self.get_object()
        serializer = RefundSaleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if sale.status != POSSale.Status.COMPLETED:
            return Response(
                {
                    "error": (
                        f"Impossible de rembourser une vente en statut "
                        f"'{sale.status}'."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            sale.transition_to("refunded")
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            POSSaleSerializer(sale, context={"request": request}).data
        )


# ---------------------------------------------------------------------------
# POSSaleItem (read-only)
# ---------------------------------------------------------------------------
class POSSaleItemViewSet(viewsets.ReadOnlyModelViewSet):
    """
    /api/v1/sales/pos-items/

    - `list`/`retrieve` : lignes de vente POS du tenant
    - `POST`/`PATCH`/`DELETE` : ❌ 405 (créées par POSService)
    - Filtrable par `pos_sale`, `product`, `variant`
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("pos_sale", "product", "variant")
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        return "pos.view"

    def get_serializer_class(self):
        if self.action == "list":
            return POSSaleItemListSerializer
        return POSSaleItemSerializer

    def get_queryset(self):
        return POSSaleItem.objects.select_related(
            "pos_sale", "product", "variant"
        ).all()