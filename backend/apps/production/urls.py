"""URLs production."""

from rest_framework.routers import DefaultRouter

from .views import ProductionStatusViewSet, ProductionTaskViewSet


router = DefaultRouter()
router.register(
    "production-statuses",
    ProductionStatusViewSet,
    basename="production-status",
)
router.register(
    "production-tasks",
    ProductionTaskViewSet,
    basename="production-task",
)

urlpatterns = router.urls