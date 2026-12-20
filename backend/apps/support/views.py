"""ViewSets SupportTicket et TicketMessage."""

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import SupportTicket, TicketMessage
from .serializers import (
    SupportTicketListSerializer,
    SupportTicketSerializer,
    TicketMessageListSerializer,
    TicketMessageSerializer,
)


# ---------------------------------------------------------------------------
# SupportTicket
# ---------------------------------------------------------------------------
class SupportTicketViewSet(viewsets.ModelViewSet):
    """
    /api/v1/support/tickets/

    CRUD sur les tickets d'assistance + isolation tenant manuelle
    (`SupportTicket` hérite de `BaseModel`, pas de `TenantAwareModel`).

    Permissions :
      - `support.view`   : list / retrieve
      - `support.manage` : create / update / delete
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("status", "priority", "category", "assigned_to")
    ordering_fields = ("created_at", "last_message_at", "priority")
    ordering = ("-last_message_at", "-created_at")

    @property
    def required_permission(self):
        mapping = {
            "list": "support.view",
            "retrieve": "support.view",
            "create": "support.manage",
            "update": "support.manage",
            "partial_update": "support.manage",
            "destroy": "support.manage",
        }
        return mapping.get(self.action, "support.view")

    def get_serializer_class(self):
        if self.action == "list":
            return SupportTicketListSerializer
        return SupportTicketSerializer

    def get_queryset(self):
        # FIX: BaseModel n'est PAS tenant-aware → filtre manuel obligatoire.
        tenant = getattr(self.request, "tenant", None)
        qs = SupportTicket.objects.select_related(
            "branch", "created_by", "assigned_to"
        )
        if tenant is not None:
            qs = qs.filter(tenant=tenant)
        else:
            qs = qs.none()
        return qs


# ---------------------------------------------------------------------------
# TicketMessage
# ---------------------------------------------------------------------------
class TicketMessageViewSet(viewsets.ModelViewSet):
    """
    /api/v1/support/ticket-messages/

    CRUD sur les messages (le `ticket` est scoped au tenant courant).

    Permissions :
      - `support.view`   : list / retrieve
      - `support.manage` : create / update / delete
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("ticket", "is_internal_note")
    ordering_fields = ("created_at",)
    ordering = ("created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "support.view",
            "retrieve": "support.view",
            "create": "support.manage",
            "update": "support.manage",
            "partial_update": "support.manage",
            "destroy": "support.manage",
        }
        return mapping.get(self.action, "support.view")

    def get_serializer_class(self):
        if self.action == "list":
            return TicketMessageListSerializer
        return TicketMessageSerializer

    def get_queryset(self):
        # FIX: isolation via ticket__tenant (BaseModel non tenant-aware).
        tenant = getattr(self.request, "tenant", None)
        qs = TicketMessage.objects.select_related("ticket", "sender")
        if tenant is not None:
            qs = qs.filter(ticket__tenant=tenant)
        else:
            qs = qs.none()
        return qs