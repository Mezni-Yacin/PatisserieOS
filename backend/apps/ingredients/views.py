"""ViewSets Ingredient."""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Ingredient
from .serializers import IngredientListSerializer, IngredientSerializer


class IngredientViewSet(viewsets.ModelViewSet):
    """
    /api/v1/catalog/ingredients/

    CRUD complet scopé tenant (TenantManager).
    Filtrable par unité : `?unit=kg`.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("sku", "name")
    filterset_fields = ("unit", "is_active")
    ordering_fields = ("sku", "average_unit_cost", "created_at")
    ordering = ("sku",)

    @property
    def required_permission(self):
        mapping = {
            "list": "ingredients.view",
            "retrieve": "ingredients.view",
            "create": "ingredients.create",
            "update": "ingredients.update",
            "partial_update": "ingredients.update",
            "destroy": "ingredients.delete",
        }
        return mapping.get(self.action, "ingredients.view")

    def get_serializer_class(self):
        if self.action == "list":
            return IngredientListSerializer
        return IngredientSerializer

    def get_queryset(self):
        return Ingredient.objects.all()