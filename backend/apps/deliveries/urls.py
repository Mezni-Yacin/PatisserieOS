"""URLs deliveries."""

from rest_framework.routers import DefaultRouter

from .views import DeliveryAddressViewSet, DeliveryViewSet


router = DefaultRouter()
router.register("delivery-addresses", DeliveryAddressViewSet, basename="delivery-address")
router.register("deliveries", DeliveryViewSet, basename="delivery")

urlpatterns = router.urls