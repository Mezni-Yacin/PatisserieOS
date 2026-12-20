"""Décorateurs de contrôle d'accès pour vues HTTP."""

from functools import wraps

from django.core.exceptions import PermissionDenied
from django.http import HttpResponseForbidden

from .services import has_permission


def require_permission(permission_code: str):
    """
    Exige une permission dans le contexte tenant courant.

    Usage :
        @require_permission("orders.create")
        def create_order(request): ...
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            tenant_id = getattr(request, "tenant_id", None)
            user = getattr(request, "user", None)

            if not has_permission(user, permission_code, tenant_id=tenant_id):
                if request.headers.get("Accept", "").startswith("application/json"):
                    return HttpResponseForbidden(
                        f"Permission requise : {permission_code}"
                    )
                raise PermissionDenied(f"Permission requise : {permission_code}")

            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def require_tenant(view_func):
    """Exige qu'un tenant soit résolu (via middleware)."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if getattr(request, "tenant", None) is None:
            raise PermissionDenied("Aucun tenant associé à cette requête.")
        return view_func(request, *args, **kwargs)
    return wrapper


def require_platform_admin(view_func):
    """Exige `is_platform_admin=True`."""
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        user = getattr(request, "user", None)
        if not user or not getattr(user, "is_platform_admin", False):
            raise PermissionDenied("Accès réservé aux super-admins plateforme.")
        return view_func(request, *args, **kwargs)
    return wrapper