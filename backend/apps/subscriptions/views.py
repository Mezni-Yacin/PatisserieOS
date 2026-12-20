"""ViewSets subscriptions."""

from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Plan, Subscription
from .serializers import (
    PlanListSerializer,
    PlanSerializer,
    SubscriptionListSerializer,
    SubscriptionSerializer,
)


class PlanViewSet(viewsets.ModelViewSet):
    """
    /api/v1/saas/plans/

    Catalogue global des plans. Accessible à tout user authentifié.
    Mutations réservées à `subscriptions.manage`.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("code", "name")
    filterset_fields = ("is_active",)
    ordering_fields = ("sort_order", "monthly_price", "created_at")
    ordering = ("sort_order", "monthly_price")

    @property
    def required_permission(self):
        mapping = {
            "list": None,   # tout authentifié peut lister le catalogue
            "retrieve": None,
            "create": "subscriptions.manage_plans",        # ✅ APRÈS
            "update": "subscriptions.manage_plans",        # ✅
            "partial_update": "subscriptions.manage_plans",# ✅
            "destroy": "subscriptions.manage_plans",       # ✅
        }
        return mapping.get(self.action, "subscriptions.manage_plans")

    def get_serializer_class(self):
        if self.action == "list":
            return PlanListSerializer
        return PlanSerializer

    def get_queryset(self):
        return Plan.objects.all()


class SubscriptionViewSet(viewsets.ModelViewSet):
    """
    /api/v1/saas/subscriptions/

    - `list`/`retrieve` : abonnements du tenant courant (platform_admin = tous)
    - `create` : souscrire pour le tenant courant
    - `cancel` : annuler
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("tenant__slug", "plan__code")
    filterset_fields = ("plan", "billing_cycle", "status", "auto_renew")
    ordering_fields = ("created_at", "starts_at", "ends_at")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "subscriptions.view",
            "retrieve": "subscriptions.view",
            "create": "subscriptions.manage",
            "update": "subscriptions.manage",
            "partial_update": "subscriptions.manage",
            "destroy": "subscriptions.manage",
            "cancel": "subscriptions.manage",
        }
        return mapping.get(self.action, "subscriptions.view")

    def get_serializer_class(self):
        if self.action == "list":
            return SubscriptionListSerializer
        return SubscriptionSerializer

    def get_queryset(self):
        user = self.request.user
        qs = Subscription.objects.select_related("tenant", "plan")
        if getattr(user, "is_platform_admin", False):
            return qs
        tenant = getattr(self.request, "tenant", None)
        if tenant is None:
            return qs.none()
        return qs.filter(tenant_id=tenant.id)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """POST /api/v1/saas/subscriptions/{id}/cancel/"""
        sub = self.get_object()
        if sub.status == Subscription.Status.CANCELLED:
            return Response(
                {"error": "Cet abonnement est déjà annulé."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        sub.status = Subscription.Status.CANCELLED
        sub.cancelled_at = timezone.now()
        sub.save()
        return Response(SubscriptionSerializer(sub).data)