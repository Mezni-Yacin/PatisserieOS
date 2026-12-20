"""URLs carts."""

from rest_framework.routers import DefaultRouter

from .views import CartItemViewSet, CartViewSet


router = DefaultRouter()
router.register("carts", CartViewSet, basename="cart")
router.register("cart-items", CartItemViewSet, basename="cart-item")

urlpatterns = router.urls