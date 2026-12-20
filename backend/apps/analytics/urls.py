"""URLs analytics."""

from rest_framework.routers import DefaultRouter

from .views import DailyBranchMetricViewSet


router = DefaultRouter()
router.register(
    "daily-branch-metrics",
    DailyBranchMetricViewSet,
    basename="daily-branch-metric",
)

urlpatterns = router.urls