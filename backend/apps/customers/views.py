"""ViewSets Customer."""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Customer
from .serializers import CustomerListSerializer, CustomerSerializer


class CustomerViewSet(viewsets.ModelViewSet):
    """
    /api/v1/crm/customers/

    CRUD complet scopé tenant (TenantManager).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("first_name", "last_name", "phone", "email", "tax_id")
    filterset_fields = ("is_active", "accepts_marketing")
    ordering_fields = ("created_at", "first_name", "last_name", "total_spent")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "customers.view",
            "retrieve": "customers.view",
            "create": "customers.create",
            "update": "customers.update",
            "partial_update": "customers.update",
            "destroy": "customers.delete",
        }
        return mapping.get(self.action, "customers.view")

    def get_serializer_class(self):
        if self.action == "list":
            return CustomerListSerializer
        return CustomerSerializer

    def get_queryset(self):
        return Customer.objects.all()