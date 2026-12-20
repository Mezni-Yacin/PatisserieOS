from django.shortcuts import render

# Create your views here.
"""ViewSets RBAC — permissions, rôles, assignations, overrides."""

from rest_framework import mixins, viewsets
from rest_framework.permissions import IsAuthenticated

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import (
    Permission,
    Role,
    UserPermissionOverride,
    UserRole,
)
from .serializers import (
    PermissionListSerializer,
    PermissionSerializer,
    RoleListSerializer,
    RoleSerializer,
    UserPermissionOverrideListSerializer,
    UserPermissionOverrideSerializer,
    UserRoleListSerializer,
    UserRoleSerializer,
)


# ---------------------------------------------------------------------------
# Permission (read-only, catalogue global)
# ---------------------------------------------------------------------------
class PermissionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    /api/v1/saas/permissions/

    Catalogue des permissions atomiques — lecture seule, non scopé tenant.
    """

    permission_classes = [IsAuthenticated, HasRBACPermission]
    search_fields = ("code", "module")
    filterset_fields = ("module",)
    ordering_fields = ("module", "code")
    ordering = ("module", "code")

    @property
    def required_permission(self):
        return "permissions.view"

    def get_serializer_class(self):
        if self.action == "list":
            return PermissionListSerializer
        return PermissionSerializer

    def get_queryset(self):
        return Permission.objects.all()


# ---------------------------------------------------------------------------
# Role (CRUD, protection système)
# ---------------------------------------------------------------------------
class RoleViewSet(viewsets.ModelViewSet):
    """
    /api/v1/saas/roles/

    - `list`/`retrieve` : rôles système (tenant=None) + rôles du tenant courant.
    - `create` : crée un rôle custom dans le tenant courant.
    - `update`/`destroy` : uniquement sur les rôles custom (jamais système).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("code", "name")
    filterset_fields = ("scope", "is_system")
    ordering_fields = ("code", "created_at")
    ordering = ("-is_system", "code")

    @property
    def required_permission(self):
        mapping = {
            "list": "permissions.view",
            "retrieve": "permissions.view",
            "create": "permissions.create",
            "update": "permissions.update",
            "partial_update": "permissions.update",
            "destroy": "permissions.delete",
        }
        return mapping.get(self.action, "permissions.view")

    def get_serializer_class(self):
        if self.action == "list":
            return RoleListSerializer
        return RoleSerializer

    def get_queryset(self):
        from django.db.models import Q

        user = self.request.user
        tenant = getattr(self.request, "tenant", None)

        if getattr(user, "is_platform_admin", False):
            return Role.objects.all()

        if tenant is None:
            # Pas de tenant → seulement les rôles système
            return Role.objects.filter(tenant__isnull=True)

        # Rôles système + rôles du tenant courant
        return Role.objects.filter(
            Q(tenant__isnull=True) | Q(tenant_id=tenant.id)
        )

    def perform_destroy(self, instance):
        # Protection : un rôle système ne peut pas être supprimé.
        if instance.is_system:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Un rôle système ne peut pas être supprimé.")
        super().perform_destroy(instance)


# ---------------------------------------------------------------------------
# UserRole (assignations)
# ---------------------------------------------------------------------------
class UserRoleViewSet(viewsets.ModelViewSet):
    """
    /api/v1/saas/user-roles/

    - `list`/`retrieve` : assignations visibles dans le tenant courant.
    - `create` : assigne un rôle.
    - `update` : active/désactive.
    - `destroy` : désassigne.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("user__email", "role__code")
    filterset_fields = ("role", "tenant", "branch", "is_active")
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "permissions.view",
            "retrieve": "permissions.view",
            "create": "permissions.assign",
            "update": "permissions.assign",
            "partial_update": "permissions.assign",
            "destroy": "permissions.assign",
        }
        return mapping.get(self.action, "permissions.view")

    def get_serializer_class(self):
        if self.action == "list":
            return UserRoleListSerializer
        return UserRoleSerializer

    def get_queryset(self):
        user = self.request.user
        tenant = getattr(self.request, "tenant", None)

        qs = UserRole.objects.select_related("user", "role", "tenant", "branch")

        if getattr(user, "is_platform_admin", False):
            return qs

        if tenant is None:
            return qs.filter(tenant__isnull=True)

        return qs.filter(tenant_id=tenant.id)


# ---------------------------------------------------------------------------
# UserPermissionOverride
# ---------------------------------------------------------------------------
class UserPermissionOverrideViewSet(viewsets.ModelViewSet):
    """
    /api/v1/saas/user-overrides/

    - `list`/`retrieve` : overrides visibles dans le tenant courant.
    - `create` : crée un override (ALLOW ou DENY).
    - `update` : change l'effet.
    - `destroy` : supprime.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("user__email", "permission__code")
    filterset_fields = ("user", "permission", "tenant", "branch", "effect")
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "permissions.view",
            "retrieve": "permissions.view",
            "create": "permissions.assign",
            "update": "permissions.assign",
            "partial_update": "permissions.assign",
            "destroy": "permissions.assign",
        }
        return mapping.get(self.action, "permissions.view")

    def get_serializer_class(self):
        if self.action == "list":
            return UserPermissionOverrideListSerializer
        return UserPermissionOverrideSerializer

    def get_queryset(self):
        user = self.request.user
        tenant = getattr(self.request, "tenant", None)

        qs = UserPermissionOverride.objects.select_related(
            "user", "permission", "tenant", "branch"
        )

        if getattr(user, "is_platform_admin", False):
            return qs

        if tenant is None:
            return qs.none()

        return qs.filter(tenant_id=tenant.id)