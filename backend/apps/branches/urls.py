"""URLs branches."""

from rest_framework.routers import DefaultRouter

from .views import BranchViewSet, DeliveryZoneViewSet


router = DefaultRouter()
router.register("branches", BranchViewSet, basename="branch")
router.register("delivery-zones", DeliveryZoneViewSet, basename="delivery-zone")

urlpatterns = router.urls