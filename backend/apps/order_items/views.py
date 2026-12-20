"""ViewSets OrderItem — lecture seule.

⚠️ `ReadOnlyModelViewSet` : POST/PATCH/DELETE retournent 405.
Les OrderItems sont créés exclusivement par OrderService.create_from_cart().
"""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import OrderItem
from .serializers import OrderItemListSerializer, OrderItemSerializer


class OrderItemViewSet(viewsets.ReadOnlyModelViewSet):
    """
    /api/v1/sales/order-items/

    - `list`/`retrieve` : lignes de commande du tenant courant
    - `POST`/`PATCH`/`DELETE` : ❌ 405 (read-only)
    - Filtrable par `order`, `product`, `variant`
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("product_name_snapshot", "product_slug")
    filterset_fields = ("order", "product", "variant")
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        # OrderItem est rattaché à une Order → la permission est `orders.view`.
        return "orders.view"

    def get_serializer_class(self):
        if self.action == "list":
            return OrderItemListSerializer
        return OrderItemSerializer

    def get_queryset(self):
        return OrderItem.objects.select_related(
            "order", "product", "variant"
        ).all()