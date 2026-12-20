"""Tests API tenants — platform admin + self-access."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.permissions.models import Role, UserRole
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
        phone="+216 22 600 600",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 600 600",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def platform_admin():
    return User.objects.create_user(
        email="super@x.tn",
        password="secret123",
        first_name="Super",
        last_name="Admin",
        phone="+216 99 600 001",
        is_platform_admin=True,
        is_staff=True,
        is_superuser=True,
    )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-a@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="A",
        phone="+216 99 600 002",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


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
# Tests — plateforme
# ---------------------------------------------------------------------------
class TestTenantPlatformAdmin:

    def test_platform_admin_lists_all_tenants(
        self, client, platform_admin, tenant_a, tenant_b
    ):
        _auth(client, platform_admin)
        resp = client.get("/api/v1/saas/tenants/")
        assert resp.status_code == 200, resp.content
        slugs = [t["slug"] for t in resp.data["results"]]
        assert "tenant-a" in slugs
        assert "tenant-b" in slugs

    def test_platform_admin_retrieves_any_tenant(
        self, client, platform_admin, tenant_b
    ):
        _auth(client, platform_admin)
        resp = client.get(f"/api/v1/saas/tenants/{tenant_b.pk}/")
        assert resp.status_code == 200, resp.content
        assert resp.data["slug"] == "tenant-b"

    def test_platform_admin_creates_tenant(self, client, platform_admin):
        _auth(client, platform_admin)
        resp = client.post(
            "/api/v1/saas/tenants/",
            {
                "name": "Nouveau Tenant",
                "slug": "nouveau",
                "email": "n@x.tn",
                "phone": "+216 22 600 999",
                "status": "active",
                "is_active": True,
                "supported_languages": ["fr", "ar"],
                "default_language": "fr",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert Tenant.objects.filter(slug="nouveau").exists()

    def test_platform_admin_suspends_tenant(
        self, client, platform_admin, tenant_a
    ):
        _auth(client, platform_admin)
        resp = client.post(f"/api/v1/saas/tenants/{tenant_a.pk}/suspend/")
        assert resp.status_code == 200, resp.content
        tenant_a.refresh_from_db()
        assert tenant_a.status == Tenant.Status.SUSPENDED
        assert tenant_a.is_active is False

    def test_platform_admin_reactivates_tenant(
        self, client, platform_admin, tenant_a
    ):
        tenant_a.status = Tenant.Status.SUSPENDED
        tenant_a.is_active = False
        tenant_a.save()

        _auth(client, platform_admin)
        resp = client.post(f"/api/v1/saas/tenants/{tenant_a.pk}/reactivate/")
        assert resp.status_code == 200, resp.content
        tenant_a.refresh_from_db()
        assert tenant_a.status == Tenant.Status.ACTIVE
        assert tenant_a.is_active is True

    def test_platform_admin_soft_deletes_tenant(
        self, client, platform_admin, tenant_a
    ):
        _auth(client, platform_admin)
        resp = client.delete(f"/api/v1/saas/tenants/{tenant_a.pk}/")
        assert resp.status_code == 204
        tenant_a.refresh_from_db()
        assert tenant_a.status == Tenant.Status.CANCELLED
        assert tenant_a.is_active is False


# ---------------------------------------------------------------------------
# Tests — self-access (/me/)
# ---------------------------------------------------------------------------
class TestTenantSelfAccess:

    def test_owner_reads_own_tenant_via_me(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/saas/tenants/me/")
        assert resp.status_code == 200, resp.content
        assert resp.data["slug"] == "tenant-a"

    def test_owner_updates_own_tenant_safe_fields(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            "/api/v1/saas/tenants/me/",
            {"legal_name": "Sarl Le Lac"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        tenant_a.refresh_from_db()
        assert tenant_a.legal_name == "Sarl Le Lac"

    def test_owner_cannot_update_status_via_me(
        self, client, owner_a, tenant_a
    ):
        """`status` n'est pas un safe field → ignoré silencieusement."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            "/api/v1/saas/tenants/me/",
            {"status": "suspended"},
            format="json",
        )
        assert resp.status_code == 200
        tenant_a.refresh_from_db()
        assert tenant_a.status == Tenant.Status.ACTIVE
        assert tenant_a.is_active is True


# ---------------------------------------------------------------------------
# Tests — protections
# ---------------------------------------------------------------------------
class TestTenantProtections:

    def test_owner_cannot_list_tenants(
        self, client, owner_a, tenant_a
    ):
        """BUSINESS_OWNER n'a pas tenants.view → 403 sur /list/."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/saas/tenants/")
        assert resp.status_code == 403

    def test_owner_cannot_retrieve_other_tenant(
        self, client, owner_a, tenant_a, tenant_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/saas/tenants/{tenant_b.pk}/")
        assert resp.status_code == 403

    def test_owner_cannot_create_tenant(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/saas/tenants/",
            {
                "name": "X", "slug": "x",
                "email": "x@x.tn", "phone": "+216 22 600 998",
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/saas/tenants/")
        assert resp.status_code == 401