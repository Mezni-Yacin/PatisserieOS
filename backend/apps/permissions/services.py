"""
Service RBAC — cœur du contrôle d'accès.

Règles de résolution (par ordre de priorité) :
  1. `user.is_platform_admin=True` → TOUTES les permissions (bypass).
  2. Override utilisateur (`UserPermissionOverride`) — DENY > ALLOW.
  3. Rôles actifs (`UserRole.is_active=True`) → union des permissions.
  4. Sinon → refus.

IMPORTANT — managers utilisés :
  - `UserRole` et `UserPermissionOverride` étendent `BaseModel` (PAS
    `TenantAwareModel`). Ils n'ont donc PAS `unscoped_objects`, seulement
    `objects`. Comme `objects` retourne toutes les lignes (pas de
    TenantManager), on filtre `tenant_id` EXPLICITEMENT dans chaque
    requête. C'est ce qui garantit l'isolation par périmètre.
"""

from typing import Optional, Set
from uuid import UUID

from django.core.cache import cache
from django.db.models import Q


# Durée de cache des permissions calculées (secondes).
_RBAC_CACHE_TTL = 300


# ---------------------------------------------------------------------------
# Permissions effectives
# ---------------------------------------------------------------------------
def get_user_permissions(
    user,
    tenant_id: Optional[UUID] = None,
    branch_id: Optional[UUID] = None,
) -> Set[str]:
    """
    Calcule l'ensemble des codes de permissions d'un user dans un périmètre.

    - `tenant_id=None`   → permissions plateforme (rôle SUPER_ADMIN uniquement).
    - `branch_id=None`   → permissions au niveau tenant (toutes branches).
    - `branch_id=<uuid>` → permissions au niveau branche (hérite du tenant).

    ⚠️ Ne lève pas d'exception si `user` est anonyme → retourne set vide.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return set()

    # 1. Bypass plateforme
    if getattr(user, "is_platform_admin", False) or getattr(user, "is_superuser", False):
        return _all_permission_codes()

    cache_key = _build_cache_key(user.pk, tenant_id, branch_id)
    cached = cache.get(cache_key)
    if cached is not None:
        return set(cached)

    # 2. Rôles actifs dans le périmètre
    granted = _permissions_from_roles(user, tenant_id, branch_id)

    # 3. Overrides (DENY l'emporte sur ALLOW)
    allows, denies = _permissions_from_overrides(user, tenant_id, branch_id)
    granted |= allows
    granted -= denies

    cache.set(cache_key, list(granted), _RBAC_CACHE_TTL)
    return granted


def has_permission(
    user,
    code: str,
    tenant_id: Optional[UUID] = None,
    branch_id: Optional[UUID] = None,
) -> bool:
    """Vérifie si un user possède une permission dans un périmètre."""
    return code in get_user_permissions(user, tenant_id, branch_id)


def get_accessible_tenants(user) -> "list[UUID]":
    """
    Retourne la liste des `tenant_id` pour lesquels le user a un rôle actif.
    Un `is_platform_admin` a accès à TOUS les tenants.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return []

    if getattr(user, "is_platform_admin", False) or getattr(user, "is_superuser", False):
        from apps.tenants.models import Tenant
        return list(
            Tenant.objects.filter(is_active=True).values_list("id", flat=True)
        )

    from apps.permissions.models import UserRole
    # FIX: UserRole.objects (pas unscoped_objects) car UserRole étend BaseModel.
    # On filtre tenant_id explicitement → isolation garantie.
    return list(
        UserRole.objects
        .filter(user=user, is_active=True, tenant__isnull=False)
        .values_list("tenant_id", flat=True)
        .distinct()
    )


def invalidate_user_cache(user_id: UUID) -> None:
    """Invalide le cache RBAC d'un user (à appeler après assignation de rôle)."""
    try:
        from django_redis import get_redis_connection
        conn = get_redis_connection("default")
        keys = conn.keys(f"rbac:perms:{user_id}:*")
        if keys:
            conn.delete(*keys)
    except Exception:
        # Fallback : pas d'invalidation ciblée possible sans Redis.
        cache.clear()


# ---------------------------------------------------------------------------
# Helpers internes
# ---------------------------------------------------------------------------
def _build_cache_key(user_pk, tenant_id, branch_id) -> str:
    t = str(tenant_id) if tenant_id else "none"
    b = str(branch_id) if branch_id else "none"
    return f"rbac:perms:{user_pk}:{t}:{b}"


def _all_permission_codes() -> Set[str]:
    cache_key = "rbac:all_codes"
    cached = cache.get(cache_key)
    if cached is not None:
        return set(cached)

    from apps.permissions.models import Permission
    codes = set(Permission.objects.values_list("code", flat=True))
    cache.set(cache_key, list(codes), _RBAC_CACHE_TTL)
    return codes


def _permissions_from_roles(user, tenant_id, branch_id) -> Set[str]:
    """Union des permissions accordées par les rôles actifs."""
    from apps.permissions.models import UserRole

    # FIX: UserRole.objects — BaseModel, filtre tenant/branch explicite plus bas
    qs = UserRole.objects.filter(user=user, is_active=True)

    if branch_id is not None:
        # Rôle de branche + rôles tenant (héritage)
        qs = qs.filter(_q_branch_or_tenant(tenant_id, branch_id))
    elif tenant_id is not None:
        # FIX: union des rôles tenant ET branches du tenant.
        # Un user avec un rôle branche A peut effectuer les actions
        # tenant-level (ex: customers.create). La restriction des DONNÉES
        # à sa branche est faite dans get_queryset() des ViewSets
        # branch-aware (Order, POSSale, etc.).
        qs = qs.filter(tenant_id=tenant_id)
    else:
        # Rôles plateforme
        qs = qs.filter(tenant_id__isnull=True, branch_id__isnull=True)

    return set(
        qs.values_list("role__permissions__code", flat=True)
    ) - {None}


def _permissions_from_overrides(user, tenant_id, branch_id):
    """Sépare les overrides ALLOW et DENY pour un périmètre."""
    from apps.permissions.models import UserPermissionOverride

    # FIX: UserPermissionOverride.objects — BaseModel
    qs = UserPermissionOverride.objects.filter(user=user)

    if branch_id is not None:
        qs = qs.filter(_q_branch_or_tenant(tenant_id, branch_id))
    elif tenant_id is not None:
        # FIX: même logique que _permissions_from_roles — inclure
        # les overrides de branche au niveau tenant.
        qs = qs.filter(tenant_id=tenant_id)
    else:
        qs = qs.none()

    allows, denies = set(), set()
    for override in qs.select_related("permission"):
        if override.effect == UserPermissionOverride.Effect.DENY:
            denies.add(override.permission.code)
        else:
            allows.add(override.permission.code)
    return allows, denies


def _q_branch_or_tenant(tenant_id, branch_id) -> Q:
    """Q() pour `branch_id=branch_id OR (branch_id IS NULL AND tenant_id=tenant_id)`."""
    return Q(branch_id=branch_id) | Q(
        branch_id__isnull=True, tenant_id=tenant_id
    )