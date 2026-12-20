"""URLs order_items."""

from rest_framework.routers import DefaultRouter

from .views import OrderItemViewSet


router = DefaultRouter()
router.register("order-items", OrderItemViewSet, basename="order-item")

urlpatterns = router.urls