"""ViewSets Order."""

from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess
from apps.carts.models import Cart
from apps.core.exceptions import (
    CartEmptyError,
    CouponInvalidError,
    InvalidTransitionError,
    ProductUnavailableError,
)

from .models import Order
from .serializers import (
    OrderCancelSerializer,
    OrderCreateFromCartSerializer,
    OrderListSerializer,
    OrderSerializer,
)
from .services import OrderService


class OrderViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    /api/v1/sales/orders/

    Read-only ViewSet + actions métier :
      - `from_cart` : créer une commande depuis un panier
      - `confirm`   : PENDING → CONFIRMED
      - `cancel`    : toute transition → CANCELLED
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("order_number", "customer__email", "customer__phone")
    filterset_fields = (
        "status",
        "payment_status",
        "source",
        "order_type",
        "branch",
        "customer",
    )
    ordering_fields = ("created_at", "grand_total", "scheduled_for")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "orders.view",
            "retrieve": "orders.view",
            "from_cart": "orders.create",
            "confirm": "orders.confirm",
            "cancel": "orders.cancel",
        }
        return mapping.get(self.action, "orders.view")

    def get_serializer_class(self):
        if self.action == "list":
            return OrderListSerializer
        if self.action == "from_cart":
            return OrderCreateFromCartSerializer
        if self.action == "cancel":
            return OrderCancelSerializer
        return OrderSerializer

    def get_queryset(self):
        return (
            Order.objects
            .select_related("customer", "branch", "coupon")
            .prefetch_related("items", "status_history")
        )

    # ------------------------------------------------------------------ #
    #  Actions
    # ------------------------------------------------------------------ #
    @action(detail=False, methods=["post"], url_path="from-cart")
    def from_cart(self, request):
        """POST /api/v1/sales/orders/from-cart/"""
        serializer = OrderCreateFromCartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # Charge le panier (TenantManager → 404 cross-tenant)
        try:
            cart = Cart.objects.get(pk=data["cart_id"])
        except Cart.DoesNotExist:
            return Response(
                {"error": "Panier introuvable."},
                status=status.HTTP_404_NOT_FOUND,
            )

        order = OrderService.create_from_cart(
            cart,
            source=data["source"],
            order_type=data["order_type"],
            scheduled_for=data.get("scheduled_for"),
            customer_notes=data.get("customer_notes", ""),
            internal_notes=data.get("internal_notes", ""),
            idempotency_key=data.get("idempotency_key") or None,
            created_by=request.user,
        )

        return Response(
            OrderSerializer(order, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        """POST /api/v1/sales/orders/{id}/confirm/"""
        order = self.get_object()
        order = OrderService.transition_to(
            order, "confirmed", changed_by=request.user
        )
        return Response(OrderSerializer(order, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """POST /api/v1/sales/orders/{id}/cancel/"""
        order = self.get_object()
        serializer = OrderCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = OrderService.cancel(
            order,
            reason=serializer.validated_data["reason"],
            changed_by=request.user,
        )
        return Response(OrderSerializer(order, context={"request": request}).data)