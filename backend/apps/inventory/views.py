"""ViewSets InventoryItem, StockMovement, Recipe, RecipeItem."""

from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess
from apps.core.exceptions import OutOfStockError

from .models import InventoryItem, Recipe, RecipeItem, StockMovement
from .serializers import (
    AdjustSerializer,
    InventoryItemListSerializer,
    InventoryItemSerializer,
    RecipeItemListSerializer,
    RecipeItemSerializer,
    RecipeListSerializer,
    RecipeSerializer,
    StockMovementListSerializer,
    StockMovementSerializer,
    WasteSerializer,
)
from .services import StockService


# ---------------------------------------------------------------------------
# InventoryItem
# ---------------------------------------------------------------------------
class InventoryItemViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/inventory-items/

    - `list`/`retrieve` : articles en stock du tenant
    - `create`/`update`/`destroy` : gestion (permission `inventory.adjust`)
    - `adjust` : ajustement (inventaire physique) via StockService
    - `waste` : déclarer une perte via StockService
    - `quantity_on_hand` est read_only → modifié via `adjust`/`waste` uniquement
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("ingredient__sku", "lot_number")
    filterset_fields = ("branch", "ingredient")
    ordering_fields = ("expiry_date", "quantity_on_hand", "created_at")
    ordering = ("expiry_date", "-created_at")

    @property
    def required_permission(self):
        mapping = {
            "list": "inventory.view",
            "retrieve": "inventory.view",
            "create": "inventory.adjust",
            "update": "inventory.adjust",
            "partial_update": "inventory.adjust",
            "destroy": "inventory.adjust",
            "adjust": "inventory.adjust",
            "waste": "inventory.waste",
        }
        return mapping.get(self.action, "inventory.view")

    def get_serializer_class(self):
        if self.action == "list":
            return InventoryItemListSerializer
        if self.action == "adjust":
            return AdjustSerializer
        if self.action == "waste":
            return WasteSerializer
        return InventoryItemSerializer

    def get_queryset(self):
        return InventoryItem.objects.select_related(
            "ingredient", "branch"
        ).all()

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.movements.exists():
            return Response(
                {"error": "Impossible de supprimer un article avec des mouvements de stock."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------ #
    #  adjust
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def adjust(self, request, pk=None):
        """POST /api/v1/ops/inventory-items/{id}/adjust/"""
        item = self.get_object()
        serializer = AdjustSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            movement = StockService.adjust(
                inventory_item=item,
                new_quantity=data["new_quantity"],
                reason=data["reason"],
                performed_by=request.user,
            )
        except (ValueError, OutOfStockError) as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        item.refresh_from_db()
        return Response(
            {
                "item": InventoryItemSerializer(item, context={"request": request}).data,
                "movement": StockMovementSerializer(movement, context={"request": request}).data,
            }
        )

    # ------------------------------------------------------------------ #
    #  waste
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def waste(self, request, pk=None):
        """POST /api/v1/ops/inventory-items/{id}/waste/"""
        item = self.get_object()
        serializer = WasteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            movement = StockService.record_movement(
                inventory_item=item,
                movement_type="waste",
                quantity_delta=-data["quantity"],
                reason=data["reason"],
                performed_by=request.user,
            )
        except (ValueError, OutOfStockError) as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        item.refresh_from_db()
        return Response(
            {
                "item": InventoryItemSerializer(item, context={"request": request}).data,
                "movement": StockMovementSerializer(movement, context={"request": request}).data,
            }
        )


# ---------------------------------------------------------------------------
# StockMovement (read-only)
# ---------------------------------------------------------------------------
class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    """
    /api/v1/ops/stock-movements/

    Journal immuable — read-only. Créé uniquement via `StockService`.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("inventory_item", "movement_type", "reference_type")
    ordering_fields = ("created_at", "balance_after")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        return "inventory.view"

    def get_serializer_class(self):
        if self.action == "list":
            return StockMovementListSerializer
        return StockMovementSerializer

    def get_queryset(self):
        return StockMovement.objects.select_related(
            "inventory_item__ingredient", "branch", "performed_by"
        ).all()


# ---------------------------------------------------------------------------
# Recipe
# ---------------------------------------------------------------------------
class RecipeViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/recipes/

    CRUD sur les recettes (fiches techniques).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("name", "product__slug")
    filterset_fields = ("product", "variant", "is_active")
    ordering_fields = ("created_at", "name")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "inventory.recipe_view",
            "retrieve": "inventory.recipe_view",
            "create": "inventory.recipe_update",
            "update": "inventory.recipe_update",
            "partial_update": "inventory.recipe_update",
            "destroy": "inventory.recipe_update",
        }
        return mapping.get(self.action, "inventory.recipe_view")

    def get_serializer_class(self):
        if self.action == "list":
            return RecipeListSerializer
        return RecipeSerializer

    def get_queryset(self):
        return Recipe.objects.select_related(
            "product", "variant"
        ).prefetch_related("items__ingredient").all()


# ---------------------------------------------------------------------------
# RecipeItem
# ---------------------------------------------------------------------------
class RecipeItemViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/recipe-items/

    CRUD sur les ingrédients d'une recette.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("recipe", "ingredient")
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "inventory.recipe_view",
            "retrieve": "inventory.recipe_view",
            "create": "inventory.recipe_update",
            "update": "inventory.recipe_update",
            "partial_update": "inventory.recipe_update",
            "destroy": "inventory.recipe_update",
        }
        return mapping.get(self.action, "inventory.recipe_view")

    def get_serializer_class(self):
        if self.action == "list":
            return RecipeItemListSerializer
        return RecipeItemSerializer

    def get_queryset(self):
        return RecipeItem.objects.select_related(
            "recipe", "ingredient"
        ).all()