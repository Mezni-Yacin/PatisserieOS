"""ViewSets Branch & DeliveryZone."""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Branch, DeliveryZone
from .serializers import (
    BranchListSerializer,
    BranchSerializer,
    DeliveryZoneListSerializer,
    DeliveryZoneSerializer,
)


# ---------------------------------------------------------------------------
# Branch
# ---------------------------------------------------------------------------
class BranchViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/branches/

    CRUD complet scopé tenant (TenantManager).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("code", "city", "address_line")
    filterset_fields = (
        "is_main",
        "is_active",
        "governorate",
        "supports_pickup",
        "supports_delivery",
        "supports_pos",
    )
    ordering_fields = ("is_main", "code", "created_at")
    ordering = ("-is_main", "code")

    @property
    def required_permission(self):
        mapping = {
            "list": "branches.view",
            "retrieve": "branches.view",
            "create": "branches.create",
            "update": "branches.update",
            "partial_update": "branches.update",
            "destroy": "branches.delete",
        }
        return mapping.get(self.action, "branches.view")

    def get_serializer_class(self):
        if self.action == "list":
            return BranchListSerializer
        return BranchSerializer

    def get_queryset(self):
        return Branch.objects.all()


# ---------------------------------------------------------------------------
# DeliveryZone
# ---------------------------------------------------------------------------
class DeliveryZoneViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/delivery-zones/

    - `branch` obligatoire dans le body (validation tenant-scopée)
    - filtrable par `branch` : `?branch=<uuid>`
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("governorate", "branch__code")
    filterset_fields = ("branch", "governorate", "is_active")
    ordering_fields = ("branch", "governorate", "created_at")
    ordering = ("branch", "governorate")

    @property
    def required_permission(self):
        # Pas de permission dédiée "delivery_zones" dans le seed → on utilise
        # branches.update pour les mutations (config de branche).
        mapping = {
            "list": "branches.view",
            "retrieve": "branches.view",
            "create": "branches.update",
            "update": "branches.update",
            "partial_update": "branches.update",
            "destroy": "branches.update",
        }
        return mapping.get(self.action, "branches.view")

    def get_serializer_class(self):
        if self.action == "list":
            return DeliveryZoneListSerializer
        return DeliveryZoneSerializer

    def get_queryset(self):
        return DeliveryZone.objects.select_related("branch").all()