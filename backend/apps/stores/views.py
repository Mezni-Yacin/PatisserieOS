"""ViewSets Store."""

from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Store
from .serializers import StoreListSerializer, StoreSerializer


class StoreViewSet(viewsets.ModelViewSet):
    """
    /api/v1/saas/stores/

    Boutique du tenant courant (1 seul par tenant).
    - `list` : 0 ou 1 élément
    - `create` : échoue si une boutique existe déjà
    - `destroy` : 405 (suppression via CASCADE Tenant)
    - `publish`/`unpublish` : actions dédiées
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("name",)
    filterset_fields = ("is_published", "accepts_online_orders")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "stores.view",
            "retrieve": "stores.view",
            "create": "stores.update",   # "créer sa boutique" = update du profil
            "update": "stores.update",
            "partial_update": "stores.update",
            "destroy": "stores.update",  # 405 override ci-dessous
            "publish": "stores.publish",
            "unpublish": "stores.publish",
        }
        return mapping.get(self.action, "stores.view")

    def get_serializer_class(self):
        if self.action == "list":
            return StoreListSerializer
        return StoreSerializer

    def get_queryset(self):
        user = self.request.user
        if getattr(user, "is_platform_admin", False):
            return Store.objects.all()
        tenant = getattr(self.request, "tenant", None)
        if tenant is None:
            return Store.objects.none()
        return Store.objects.filter(tenant_id=tenant.id)

    def destroy(self, request, *args, **kwargs):
        """La boutique ne peut pas être supprimée manuellement."""
        return Response(
            {"error": "Une boutique ne peut pas être supprimée manuellement "
                      "(elle est supprimée avec le tenant)."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    # ------------------------------------------------------------------ #
    #  Actions
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        """POST /api/v1/saas/stores/{id}/publish/"""
        store = self.get_object()
        if store.is_published:
            return Response(
                {"error": "Cette boutique est déjà publiée."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # .update() évite full_clean() complet + met à jour updated_at
        Store.objects.filter(pk=store.pk).update(
            is_published=True, updated_at=timezone.now()
        )
        store.refresh_from_db()
        return Response(StoreSerializer(store, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def unpublish(self, request, pk=None):
        """POST /api/v1/saas/stores/{id}/unpublish/"""
        store = self.get_object()
        if not store.is_published:
            return Response(
                {"error": "Cette boutique n'est pas publiée."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        Store.objects.filter(pk=store.pk).update(
            is_published=False, updated_at=timezone.now()
        )
        store.refresh_from_db()
        return Response(StoreSerializer(store, context={"request": request}).data)