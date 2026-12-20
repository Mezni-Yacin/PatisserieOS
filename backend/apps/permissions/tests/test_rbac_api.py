"""Tests API RBAC — rôles, assignations, overrides."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.core.models import tenant_context
from apps.permissions.models import (
    Permission,
    Role,
    UserRole,
)
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def tenant():
    return Tenant.objects.create(
        name="T RBAC",
        slug="t-rbac",
        email="t-rbac@x.tn",
        phone="+216 22 400 400",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def owner(tenant):
    u = User.objects.create_user(
        email="owner-rbac@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="RBAC",
        phone="+216 99 400 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant, is_active=True)
    return u


@pytest.fixture
def client():
    return APIClient()


def _auth(client, user, tenant_slug):
    resp = client.post(
        "/api/v1/auth/login/",
        {"email": user.email, "password": "secret123"},
        format="json",
    )
    assert resp.status_code == 200, resp.content
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")
    client.defaults["HTTP_X_TENANT_SLUG"] = tenant_slug
    return client


# ---------------------------------------------------------------------------
# Permissions
# ---------------------------------------------------------------------------
class TestPermissionsAPI:

    def test_list_permissions(self, client, owner, tenant):
        """
        Le catalogue est paginé à 50/page par défaut.
        On filtre par module pour éviter la pagination.
        """
        _auth(client, owner, tenant.slug)
        resp = client.get("/api/v1/saas/permissions/?module=orders")
        assert resp.status_code == 200, resp.content
        codes = [p["code"] for p in resp.data["results"]]
        assert "orders.create" in codes
        assert "orders.view" in codes

    def test_filter_by_module(self, client, owner, tenant):
        _auth(client, owner, tenant.slug)
        resp = client.get("/api/v1/saas/permissions/?module=permissions")
        assert resp.status_code == 200
        codes = [p["code"] for p in resp.data["results"]]
        assert all(c.startswith("permissions.") for c in codes)


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------
class TestRolesAPI:

    def test_list_roles_includes_system_and_tenant(
        self, client, owner, tenant
    ):
        with tenant_context(tenant.id):
            Role.objects.create(
                tenant=tenant,
                code="CUSTOM_ROLE",
                name={"fr": "Custom"},
                scope="tenant",
            )

        _auth(client, owner, tenant.slug)
        resp = client.get("/api/v1/saas/roles/")
        assert resp.status_code == 200, resp.content
        codes = [r["code"] for r in resp.data["results"]]
        assert "BUSINESS_OWNER" in codes   # système
        assert "CUSTOM_ROLE" in codes      # tenant

    def test_create_custom_role(self, client, owner, tenant):
        _auth(client, owner, tenant.slug)
        perm = Permission.objects.get(code="orders.view")

        resp = client.post(
            "/api/v1/saas/roles/",
            {
                "code": "MY_CASHIER",
                "name": {"fr": "Caissier custom", "en": "Custom cashier"},
                "scope": "tenant",
                "permission_ids": [str(perm.id)],
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content

        role = Role.objects.get(code="MY_CASHIER", tenant=tenant)
        assert role.is_system is False
        assert role.permissions.filter(code="orders.view").exists()

    def test_cannot_modify_system_role(self, client, owner, tenant):
        _auth(client, owner, tenant.slug)
        sys_role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)

        resp = client.patch(
            f"/api/v1/saas/roles/{sys_role.pk}/",
            {"name": {"fr": "Modifié"}},
            format="json",
        )
        assert resp.status_code == 400, resp.content

    def test_cannot_delete_system_role(self, client, owner, tenant):
        _auth(client, owner, tenant.slug)
        sys_role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)

        resp = client.delete(f"/api/v1/saas/roles/{sys_role.pk}/")
        assert resp.status_code == 403, resp.content


# ---------------------------------------------------------------------------
# UserRoles
# ---------------------------------------------------------------------------
class TestUserRolesAPI:

    def test_list_user_roles_scoped_to_tenant(self, client, owner, tenant):
        _auth(client, owner, tenant.slug)
        resp = client.get("/api/v1/saas/user-roles/")
        assert resp.status_code == 200, resp.content
        # Le owner a un UserRole dans ce tenant → au moins 1 ligne
        assert len(resp.data["results"]) >= 1

    def test_create_user_role_with_tenant_role(
        self, client, owner, tenant
    ):
        """Assigner ADMIN (tenant-scoped, pas besoin de branche)."""
        target = User.objects.create_user(
            email="target-rbac@x.tn",
            password="x",
            first_name="T",
            last_name="User",
            phone="+216 99 400 002",
        )
        admin_role = Role.objects.get(code="ADMIN", is_system=True)

        _auth(client, owner, tenant.slug)
        resp = client.post(
            "/api/v1/saas/user-roles/",
            {
                "user": str(target.pk),
                "role": str(admin_role.pk),
                "tenant": str(tenant.pk),
                "is_active": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert UserRole.objects.filter(
            user=target, role=admin_role, tenant=tenant
        ).exists()


# ---------------------------------------------------------------------------
# Overrides
# ---------------------------------------------------------------------------
class TestUserOverridesAPI:

    def test_create_deny_override(self, client, owner, tenant):
        _auth(client, owner, tenant.slug)
        perm = Permission.objects.get(code="orders.create")

        resp = client.post(
            "/api/v1/saas/user-overrides/",
            {
                "user": str(owner.pk),
                "permission": str(perm.id),
                "tenant": str(tenant.id),
                "effect": "deny",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["effect"] == "deny"

    def test_list_overrides_scoped_to_tenant(self, client, owner, tenant):
        _auth(client, owner, tenant.slug)
        resp = client.get("/api/v1/saas/user-overrides/")
        assert resp.status_code == 200