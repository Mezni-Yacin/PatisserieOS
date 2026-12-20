"""URLs customizations."""

from rest_framework.routers import DefaultRouter

from .views import (
    CustomizationOptionViewSet,
    CustomizationViewSet,
    ProductCustomizationViewSet,
)


router = DefaultRouter()
router.register("customizations", CustomizationViewSet, basename="customization")
router.register(
    "customization-options",
    CustomizationOptionViewSet,
    basename="customization-option",
)
router.register(
    "product-customizations",
    ProductCustomizationViewSet,
    basename="product-customization",
)

urlpatterns = router.urls