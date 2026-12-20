"""URLs cash_register."""

from rest_framework.routers import DefaultRouter

from .views import CashRegisterViewSet, CashSessionViewSet


router = DefaultRouter()
router.register("cash-registers", CashRegisterViewSet, basename="cash-register")
router.register("cash-sessions", CashSessionViewSet, basename="cash-session")

urlpatterns = router.urls