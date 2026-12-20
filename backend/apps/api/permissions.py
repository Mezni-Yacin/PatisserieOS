"""Permissions DRF : accès tenant + RBAC."""

from rest_framework.permissions import BasePermission

from apps.permissions.services import (
    get_accessible_tenants,
    get_user_permissions,
    has_permission,
)


class HasTenantAccess(BasePermission):
    """
    Vérifie que l'utilisateur a accès au tenant résolu par le middleware.

    - `is_platform_admin` → accès à tous les tenants.
    - Sinon → le tenant doit être dans `UserRole` actifs.
    """

    message = "Vous n'avez pas accès à cette pâtisserie."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "is_platform_admin", False):
            return True

        tenant = getattr(request, "tenant", None)
        if tenant is None:
            return True  # pas de tenant → la vue gère

        allowed_tenant_ids = {str(t) for t in get_accessible_tenants(user)}
        return str(tenant.id) in allowed_tenant_ids


class HasRBACPermission(BasePermission):
    """
    Vérifie qu'un user a une permission RBAC dans le contexte tenant courant.

    La permission attendue est lue sur `view.required_permission`.
    """

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False

        code = getattr(view, "required_permission", None)
        if code is None:
            return True

        tenant = getattr(request, "tenant", None)
        tenant_id = tenant.id if tenant else None

        return has_permission(user, code, tenant_id=tenant_id)


class HasAnyRBACPermission(BasePermission):
    """Vérifie qu'un user a AU MOINS UNE des permissions listées."""

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False

        codes = getattr(view, "required_permissions", None) or []
        if not codes:
            return True

        if getattr(user, "is_platform_admin", False):
            return True

        tenant = getattr(request, "tenant", None)
        tenant_id = tenant.id if tenant else None
        user_codes = get_user_permissions(user, tenant_id=tenant_id)
        return any(c in user_codes for c in codes)