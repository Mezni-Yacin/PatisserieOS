"""URLs qr_codes."""

from rest_framework.routers import DefaultRouter

from .views import QRCodeViewSet


router = DefaultRouter()
router.register(
    "qr-codes",
    QRCodeViewSet,
    basename="qr-code",
)

urlpatterns = router.urls