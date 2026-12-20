"""URLs products."""

from rest_framework.routers import DefaultRouter

from .views import (
    BranchProductAvailabilityViewSet,
    ProductImageViewSet,
    ProductViewSet,
)


router = DefaultRouter()
router.register("products", ProductViewSet, basename="product")
router.register("product-images", ProductImageViewSet, basename="product-image")
router.register(
    "availabilities",
    BranchProductAvailabilityViewSet,
    basename="branch-product-availability",
)

urlpatterns = router.urls