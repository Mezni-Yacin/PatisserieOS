"""Tests API stores — CRUD + isolation + publish."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.stores.models import Store
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def tenant_a():
    return Tenant.objects.create(
        name="Tenant A",
        slug="tenant-a",
        email="a@x.tn",
        phone="+216 22 800 800",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 800 800",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-st@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="Store",
        phone="+216 99 800 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def inventory_manager_a(tenant_a):
    """INVENTORY_MANAGER : tenant-scoped, n'a PAS stores.publish."""
    u = User.objects.create_user(
        email="inv-st@x.tn",
        password="secret123",
        first_name="Inv",
        last_name="Manager",
        phone="+216 99 800 003",
    )
    role = Role.objects.get(code="INVENTORY_MANAGER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def store_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Store.objects.create(
            name={"fr": "Lac Pâtisserie"},
            contact_phone="+216 22 800 801",
            is_published=True,
        )


@pytest.fixture
def store_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Store.objects.create(
            name={"fr": "Menzah Pâtisserie"},
            contact_phone="+216 55 800 801",
        )


@pytest.fixture
def client():
    return APIClient()


def _auth(client, user, tenant_slug=None):
    resp = client.post(
        "/api/v1/auth/login/",
        {"email": user.email, "password": "secret123"},
        format="json",
    )
    assert resp.status_code == 200, resp.content
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")
    if tenant_slug:
        client.defaults["HTTP_X_TENANT_SLUG"] = tenant_slug
    return client


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
class TestStoreAPI:

    def test_list_returns_only_own_store(
        self, client, owner_a, tenant_a, store_a, store_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/saas/stores/")
        assert resp.status_code == 200, resp.content
        assert len(resp.data["results"]) == 1
        assert resp.data["results"][0]["id"] == str(store_a.id)

    def test_list_returns_empty_when_no_store(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/saas/stores/")
        assert resp.status_code == 200
        assert resp.data["results"] == []

    def test_create_store(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/saas/stores/",
            {
                "name": {"fr": "Nouvelle Boutique"},
                "contact_phone": "+216 22 800 802",
                "primary_color": "#FF0000",
                "secondary_color": "#00FF00",
                "accepts_online_orders": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # FIX: unscoped_objects — hors tenant_context
        assert Store.unscoped_objects.filter(tenant=tenant_a).exists()

    def test_create_duplicate_fails(
        self, client, owner_a, tenant_a, store_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/saas/stores/",
            {"name": {"fr": "Duplicate"}},
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_update_store(self, client, owner_a, tenant_a, store_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/saas/stores/{store_a.pk}/",
            {"tagline": {"fr": "Les meilleurs gâteaux"}},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        store_a.refresh_from_db()
        assert store_a.tagline["fr"] == "Les meilleurs gâteaux"

    def test_cannot_access_other_tenant_store(
        self, client, owner_a, tenant_a, store_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/saas/stores/{store_b.pk}/")
        assert resp.status_code == 404

    def test_publish_with_permission(
        self, client, owner_a, tenant_a, store_a
    ):
        # FIX: unscoped_objects pour modifier is_published hors contexte
        Store.unscoped_objects.filter(pk=store_a.pk).update(is_published=False)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"/api/v1/saas/stores/{store_a.pk}/publish/")
        assert resp.status_code == 200, resp.content
        store_a.refresh_from_db()
        assert store_a.is_published is True

    def test_inventory_manager_cannot_publish(
        self, client, inventory_manager_a, tenant_a, store_a
    ):
        """Un user sans stores.publish → 403."""
        Store.unscoped_objects.filter(pk=store_a.pk).update(is_published=False)

        _auth(client, inventory_manager_a, tenant_a.slug)
        resp = client.post(f"/api/v1/saas/stores/{store_a.pk}/publish/")
        assert resp.status_code == 403

    def test_unpublish(self, client, owner_a, tenant_a, store_a):
        # store_a est déjà published=True
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"/api/v1/saas/stores/{store_a.pk}/unpublish/")
        assert resp.status_code == 200, resp.content
        store_a.refresh_from_db()
        assert store_a.is_published is False

    def test_destroy_not_allowed(
        self, client, owner_a, tenant_a, store_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"/api/v1/saas/stores/{store_a.pk}/")
        assert resp.status_code == 405
        # FIX: unscoped_objects
        assert Store.unscoped_objects.filter(pk=store_a.pk).exists()

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/saas/stores/")
        assert resp.status_code == 401