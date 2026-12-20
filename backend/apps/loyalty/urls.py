"""URLs loyalty."""

from rest_framework.routers import DefaultRouter

from .views import (
    LoyaltyAccountViewSet,
    LoyaltyProgramViewSet,
    LoyaltyTransactionViewSet,
)


router = DefaultRouter()
router.register(
    "loyalty-programs",
    LoyaltyProgramViewSet,
    basename="loyalty-program",
)
router.register(
    "loyalty-accounts",
    LoyaltyAccountViewSet,
    basename="loyalty-account",
)
router.register(
    "loyalty-transactions",
    LoyaltyTransactionViewSet,
    basename="loyalty-transaction",
)

urlpatterns = router.urls