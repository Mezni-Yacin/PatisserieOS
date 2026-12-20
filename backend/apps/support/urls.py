"""URLs support."""

from rest_framework.routers import DefaultRouter

from .views import SupportTicketViewSet, TicketMessageViewSet


router = DefaultRouter()
router.register(
    "tickets",
    SupportTicketViewSet,
    basename="support-ticket",
)
router.register(
    "ticket-messages",
    TicketMessageViewSet,
    basename="ticket-message",
)

urlpatterns = router.urls