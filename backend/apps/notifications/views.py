"""ViewSets Notification et DeviceToken."""

from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import DeviceToken, Notification
from .serializers import (
    DeviceTokenListSerializer,
    DeviceTokenSerializer,
    NotificationListSerializer,
    NotificationSerializer,
)


# ---------------------------------------------------------------------------
# Notification
# ---------------------------------------------------------------------------
class NotificationViewSet(viewsets.ModelViewSet):
    """
    /api/v1/support/notifications/

    - Un utilisateur voit **ses** notifications (`recipient=request.user`).
    - Seul un user avec `notifications.manage` peut créer (envoyer).
    - `mark-read` et `mark-all-read` : marquent les siennes comme lues.

    Permissions :
      - `notifications.view`   : list / retrieve / mark-read / mark-all-read /
                                 update / partial_update / destroy
                                 (toutes limitées aux siennes par le queryset)
      - `notifications.manage` : create (envoi)
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("channel", "event_type", "is_read")
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "notifications.view",
            "retrieve": "notifications.view",
            "create": "notifications.manage",
            "update": "notifications.view",
            "partial_update": "notifications.view",
            "destroy": "notifications.view",
            "mark_read": "notifications.view",
            "mark_all_read": "notifications.view",
        }
        return mapping.get(self.action, "notifications.view")

    def get_serializer_class(self):
        if self.action == "list":
            return NotificationListSerializer
        return NotificationSerializer

    def get_queryset(self):
        # FIX: un user ne voit que ses propres notifications.
        # Pas de filter tenant : les notifications sont personnelles et
        # peuvent avoir `tenant=None` (notifications système).
        return Notification.objects.filter(
            recipient=self.request.user
        ).select_related("recipient", "tenant")

    # ------------------------------------------------------------------ #
    # Action : marquer une notification comme lue
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"], url_path="mark-read")
    def mark_read(self, request, pk=None):
        """
        POST /api/v1/support/notifications/{id}/mark-read/

        Délègue à `Notification.mark_as_read()` (idempotent, met à jour
        `is_read=True` + `read_at=now()`).
        """
        notification = self.get_object()
        notification.mark_as_read()
        notification.refresh_from_db()
        return Response(
            NotificationSerializer(notification, context={"request": request}).data
        )

    # ------------------------------------------------------------------ #
    # Action : marquer toutes les notifications comme lues
    # ------------------------------------------------------------------ #
    @action(detail=False, methods=["post"], url_path="mark-all-read")
    def mark_all_read(self, request):
        """
        POST /api/v1/support/notifications/mark-all-read/

        Met à jour en masse les notifications non lues de l'utilisateur
        courant. Retourne le nombre mis à jour.

        NOTE : `queryset.update()` bypasse `save()`/`full_clean()`, mais
        ici c'est safe : on positionne `is_read=True` ET `read_at=now()`
        simultanément → la CheckConstraint `notification_is_read_consistency`
        reste satisfaite.
        """
        qs = self.get_queryset().filter(is_read=False)
        now = timezone.now()
        updated = qs.update(is_read=True, read_at=now)
        return Response({"marked": updated})


# ---------------------------------------------------------------------------
# DeviceToken
# ---------------------------------------------------------------------------
class DeviceTokenViewSet(viewsets.ModelViewSet):
    """
    /api/v1/support/device-tokens/

    - Chaque utilisateur gère **ses** jetons push (création à la connexion
      mobile, désactivation à la déconnexion).
    - Le queryset est filtré sur `user=request.user` → isolation naturelle.
    - Toutes les actions nécessitent `notifications.view` (grant à tous les
      rôles dans la migration).

    Permissions : `notifications.view` pour toutes les actions.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("platform", "is_active")
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "notifications.view",
            "retrieve": "notifications.view",
            "create": "notifications.view",
            "update": "notifications.view",
            "partial_update": "notifications.view",
            "destroy": "notifications.view",
        }
        return mapping.get(self.action, "notifications.view")

    def get_serializer_class(self):
        if self.action == "list":
            return DeviceTokenListSerializer
        return DeviceTokenSerializer

    def get_queryset(self):
        # FIX: isolation user — chacun voit/gère ses propres jetons.
        return DeviceToken.objects.filter(user=self.request.user)