"""Configuration pytest globale."""

import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _clear_cache_between_tests():
    """
    Vide le cache Django avant et après chaque test.

    Nécessaire car le TenantMiddleware cache les tenants par slug
    (`tenant_by_slug:tenant-a`). Entre deux tests, pytest-django crée
    un nouveau Tenant avec le même slug mais un UUID différent — sans
    ce fixture, le middleware renverrait l'ancien tenant (ID stale) et
    `HasTenantAccess` échouerait avec 403.
    """
    cache.clear()
    yield
    cache.clear()