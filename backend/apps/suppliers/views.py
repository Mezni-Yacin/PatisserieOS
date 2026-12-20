"""ViewSets Supplier."""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Supplier
from .serializers import SupplierListSerializer, SupplierSerializer


class SupplierViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/suppliers/

    CRUD complet scopé tenant (TenantManager).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("name", "contact_name", "phone", "email", "tax_id")
    filterset_fields = ("is_active", "governorate")
    ordering_fields = ("name", "created_at", "payment_terms_days")
    ordering = ("name",)

    @property
    def required_permission(self):
        mapping = {
            "list": "suppliers.view",
            "retrieve": "suppliers.view",
            "create": "suppliers.create",
            "update": "suppliers.update",
            "partial_update": "suppliers.update",
            "destroy": "suppliers.delete",
        }
        return mapping.get(self.action, "suppliers.view")

    def get_serializer_class(self):
        if self.action == "list":
            return SupplierListSerializer
        return SupplierSerializer

    def get_queryset(self):
        return Supplier.objects.all()