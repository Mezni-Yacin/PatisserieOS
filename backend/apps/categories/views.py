"""ViewSets Category."""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Category
from .serializers import CategoryListSerializer, CategorySerializer


class CategoryViewSet(viewsets.ModelViewSet):
    """
    /api/v1/catalog/categories/

    CRUD complet scopé tenant (TenantManager).
    Filtrable par parent : `?parent=<uuid>` (ou `?parent=null` pour les racines).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("slug", "name")
    filterset_fields = ("parent", "is_active")
    ordering_fields = ("sort_order", "created_at", "slug")
    ordering = ("sort_order", "created_at")

    @property
    def required_permission(self):
        mapping = {
            "list": "categories.view",
            "retrieve": "categories.view",
            "create": "categories.create",
            "update": "categories.update",
            "partial_update": "categories.update",
            "destroy": "categories.delete",
        }
        return mapping.get(self.action, "categories.view")

    def get_serializer_class(self):
        if self.action == "list":
            return CategoryListSerializer
        return CategorySerializer

    def get_queryset(self):
        return Category.objects.all()