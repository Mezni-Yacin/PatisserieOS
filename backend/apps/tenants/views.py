"""ViewSets Tenant."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Tenant
from .serializers import (
    TenantCreateSerializer,
    TenantListSerializer,
    TenantReadSerializer,
    TenantSelfUpdateSerializer,
    TenantUpdateSerializer,
)


class TenantViewSet(viewsets.ModelViewSet):
    """
    /api/v1/saas/tenants/

    - `list`/`retrieve`/`create`/`update`/`destroy`/`suspend`/`reactivate`
      → platform_admin uniquement (via RBAC `tenants.*`).
    - `me` → self-access pour le tenant courant (read + safe update).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("name", "slug", "email", "phone", "legal_name", "tax_id")
    filterset_fields = ("status", "is_active", "default_language", "default_currency")
    ordering_fields = ("created_at", "name", "slug")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "tenants.view",
            "retrieve": "tenants.view",
            "create": "tenants.create",
            "update": "tenants.update",
            "partial_update": "tenants.update",
            "destroy": "tenants.update",
            "suspend": "tenants.suspend",
            "reactivate": "tenants.reactivate",
            "me": "tenants.view",  # contourné par permission_classes override
        }
        return mapping.get(self.action, "tenants.view")

    def get_serializer_class(self):
        if self.action == "list":
            return TenantListSerializer
        if self.action == "create":
            return TenantCreateSerializer
        if self.action in ("update", "partial_update"):
            return TenantUpdateSerializer
        return TenantReadSerializer

    def get_queryset(self):
        """Platform admin → tous ; sinon → self uniquement."""
        user = self.request.user
        if getattr(user, "is_platform_admin", False):
            return Tenant.objects.all()
        tenant = getattr(self.request, "tenant", None)
        if tenant is None:
            return Tenant.objects.none()
        return Tenant.objects.filter(pk=tenant.pk)

    def destroy(self, request, *args, **kwargs):
        """Soft-delete : CANCELLED + is_active=False (jamais de DELETE SQL)."""
        instance = self.get_object()
        if instance.status == Tenant.Status.CANCELLED:
            return Response(
                {"error": "Ce tenant est déjà résilié."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        instance.status = Tenant.Status.CANCELLED
        instance.is_active = False
        instance.save()
        return Response(status=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------------ #
    #  Self-access
    # ------------------------------------------------------------------ #
    @action(
        detail=False,
        methods=["get", "patch", "put"],
        permission_classes=[IsAuthenticated, HasTenantAccess],
    )
    def me(self, request):
        """
        GET    /api/v1/saas/tenants/me/ — lire son propre tenant
        PATCH  /api/v1/saas/tenants/me/ — mise à jour partielle (safe fields)
        PUT    /api/v1/saas/tenants/me/ — mise à jour complète (safe fields)
        """
        tenant = getattr(request, "tenant", None)
        if tenant is None:
            return Response(
                {"error": "Aucun tenant dans le contexte."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if request.method in ("PATCH", "PUT"):
            serializer = TenantSelfUpdateSerializer(
                tenant,
                data=request.data,
                partial=(request.method == "PATCH"),
                context={"request": request},
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            tenant.refresh_from_db()

        return Response(TenantReadSerializer(tenant).data)

    # ------------------------------------------------------------------ #
    #  Actions plateforme
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def suspend(self, request, pk=None):
        """POST /api/v1/saas/tenants/{id}/suspend/"""
        tenant = self.get_object()
        if tenant.status == Tenant.Status.SUSPENDED:
            return Response(
                {"error": "Ce tenant est déjà suspendu."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        tenant.status = Tenant.Status.SUSPENDED
        tenant.is_active = False
        tenant.save()
        return Response(TenantReadSerializer(tenant).data)

    @action(detail=True, methods=["post"])
    def reactivate(self, request, pk=None):
        """POST /api/v1/saas/tenants/{id}/reactivate/"""
        tenant = self.get_object()
        if tenant.status == Tenant.Status.ACTIVE and tenant.is_active:
            return Response(
                {"error": "Ce tenant est déjà actif."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        tenant.status = Tenant.Status.ACTIVE
        tenant.is_active = True
        tenant.save()
        return Response(TenantReadSerializer(tenant).data)