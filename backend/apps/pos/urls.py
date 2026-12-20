"""URLs pos."""

from rest_framework.routers import DefaultRouter

from .views import POSSaleItemViewSet, POSSaleViewSet


router = DefaultRouter()
router.register("pos-sales", POSSaleViewSet, basename="pos-sale")
router.register("pos-items", POSSaleItemViewSet, basename="pos-item")

urlpatterns = router.urls