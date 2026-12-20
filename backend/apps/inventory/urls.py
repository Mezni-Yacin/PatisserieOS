"""URLs inventory."""

from rest_framework.routers import DefaultRouter

from .views import (
    InventoryItemViewSet,
    RecipeItemViewSet,
    RecipeViewSet,
    StockMovementViewSet,
)


router = DefaultRouter()
router.register("inventory-items", InventoryItemViewSet, basename="inventory-item")
router.register("stock-movements", StockMovementViewSet, basename="stock-movement")
router.register("recipes", RecipeViewSet, basename="recipe")
router.register("recipe-items", RecipeItemViewSet, basename="recipe-item")

urlpatterns = router.urls