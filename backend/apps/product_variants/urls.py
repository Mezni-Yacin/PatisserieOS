"""URLs product_variants."""

from rest_framework.routers import DefaultRouter

from .views import ProductVariantViewSet


router = DefaultRouter()
router.register("variants", ProductVariantViewSet, basename="variant")

urlpatterns = router.urls