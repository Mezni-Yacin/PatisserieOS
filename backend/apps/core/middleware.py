"""
Middleware multi-tenant.

Résout le tenant courant à chaque requête HTTP et l'injecte dans le
`ContextVar` utilisé par `TenantManager` (isolation lecture + écriture).

Ordre de résolution (le premier qui matche gagne) :
  1. Custom domain        → `Tenant.custom_domain == Host`
  2. Sous-domaine         → `<slug>.<TENANT_BASE_DOMAIN>`
  3. En-tête HTTP         → `X-Tenant-Slug: <slug>`
  4. Aucun tenant

Les URLs listées dans `TENANT_URL_EXEMPT_PREFIXES` bypassent la résolution.
"""

import logging
from typing import Optional

from django.conf import settings
from django.core.cache import cache
from django.http import Http404, HttpRequest, HttpResponse

from apps.core.models import (
    reset_current_tenant_id,
    set_current_tenant_id,
)

logger = logging.getLogger(__name__)


class TenantMiddleware:
    """Middleware de résolution du tenant courant."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.base_domain = getattr(settings, "TENANT_BASE_DOMAIN", "").lower()
        self.header_name = getattr(settings, "TENANT_HEADER_NAME", "X-Tenant-Slug")
        self.exempt_prefixes = tuple(
            getattr(settings, "TENANT_URL_EXEMPT_PREFIXES", ())
        )
        self.require_tenant = getattr(settings, "TENANT_REQUIRE_TENANT", False)
        self.cache_ttl = getattr(settings, "TENANT_CACHE_TTL", 300)

    # ------------------------------------------------------------------ #
    #  Point d'entrée
    # ------------------------------------------------------------------ #
    def __call__(self, request: HttpRequest) -> HttpResponse:
        # 1. URLs exemptées → aucun contexte tenant, on laisse passer.
        if request.path.startswith(self.exempt_prefixes):
            request.tenant = None
            request.tenant_id = None
            return self.get_response(request)

        # 2. Résolution du tenant
        tenant = self._resolve_tenant(request)
        request.tenant = tenant
        request.tenant_id = tenant.id if tenant else None

        # 3. Si un tenant est requis et absent → 404
        if self.require_tenant and tenant is None:
            raise Http404("Aucun tenant associé à cette requête.")

        # 4. Injecter le contexte et exécuter la vue
        token = set_current_tenant_id(request.tenant_id)
        try:
            response = self.get_response(request)
        finally:
            reset_current_tenant_id(token)

        return response

    # ------------------------------------------------------------------ #
    #  Résolution
    # ------------------------------------------------------------------ #
    def _resolve_tenant(self, request: HttpRequest):
        host = self._get_host(request)

        # --- 1. Custom domain ------------------------------------------
        if host:
            tenant = self._resolve_by_custom_domain(host)
            if tenant:
                return tenant

        # --- 2. Sous-domaine -------------------------------------------
        if host:
            tenant = self._resolve_by_subdomain(host)
            if tenant:
                return tenant

        # --- 3. En-tête HTTP (dev / mobile) ----------------------------
        header_slug = request.META.get(
            f"HTTP_{self.header_name.upper().replace('-', '_')}"
        )
        if header_slug:
            tenant = self._resolve_by_slug(header_slug.strip().lower())
            if tenant:
                return tenant

        return None

    def _get_host(self, request: HttpRequest) -> Optional[str]:
        """Retourne le host sans port, ou None si invalide."""
        try:
            host = request.get_host()  # valide contre ALLOWED_HOSTS
        except Exception:
            return None
        # Strip le port : "lac.lvh.me:8000" → "lac.lvh.me"
        return host.split(":")[0].lower()

    # ------------------------------------------------------------------ #
    #  Résolveurs (avec cache)
    # ------------------------------------------------------------------ #
    def _resolve_by_custom_domain(self, host: str):
        """Résout via `Tenant.custom_domain`."""
        cache_key = f"tenant_by_host:{host}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached or None  # False = miss négatif

        from apps.tenants.models import Tenant

        try:
            # ✅ FIX — Tenant.objects est déjà non-scoped
            tenant = (
                Tenant.objects.only(
                    "id", "slug", "status", "is_active"
                )
                .filter(
                    custom_domain=host,
                    is_active=True,
                    status=Tenant.Status.ACTIVE,
                )
                .first()
            )
            cache.set(cache_key, tenant, self.cache_ttl)
            return tenant
        except Exception:
            logger.exception("Erreur résolution tenant par custom_domain")
            return None

    def _resolve_by_subdomain(self, host: str):
        """Résout via `<slug>.<TENANT_BASE_DOMAIN>`."""
        if not self.base_domain:
            return None

        suffix = f".{self.base_domain}"
        if not host.endswith(suffix):
            return None

        slug = host[: -len(suffix)]
        # Refuse "www" et les sous-domaines imbriqués (ex: api.lac.patisserieos.tn)
        if not slug or "." in slug or slug == "www":
            return None

        return self._resolve_by_slug(slug)

    def _resolve_by_slug(self, slug: str):
        """Résout par `slug` (avec cache)."""
        cache_key = f"tenant_by_slug:{slug}"
        cached = cache.get(cache_key)
        if cached is not None:
            return cached or None

        from apps.tenants.models import Tenant

        try:
            # ✅ FIX
            tenant = (
                Tenant.objects.only(
                    "id", "slug", "status", "is_active"
                )
                .filter(
                    slug=slug,
                    is_active=True,
                    status=Tenant.Status.ACTIVE,
                )
                .first()
            )
            cache.set(cache_key, tenant, self.cache_ttl)
            return tenant
        except Exception:
            logger.exception("Erreur résolution tenant par slug")
            return None


# ---------------------------------------------------------------------------
# Invalidation du cache à la sauvegarde / suppression d'un Tenant
# ---------------------------------------------------------------------------
def invalidate_tenant_cache(tenant_slug: str = None, custom_domain: str = None):
    """Invalide les entrées de cache pour un tenant donné."""
    if tenant_slug:
        cache.delete(f"tenant_by_slug:{tenant_slug.lower()}")
    if custom_domain:
        cache.delete(f"tenant_by_host:{custom_domain.lower()}")


def _tenant_post_save(sender, instance, **kwargs):
    """Invalide le cache quand un Tenant change."""
    invalidate_tenant_cache(
        tenant_slug=instance.slug,
        custom_domain=instance.custom_domain or None,
    )


def _tenant_post_delete(sender, instance, **kwargs):
    """Idem à la suppression."""
    invalidate_tenant_cache(
        tenant_slug=instance.slug,
        custom_domain=instance.custom_domain or None,
    )