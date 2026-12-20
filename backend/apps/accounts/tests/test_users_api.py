"""Tests API utilisateurs — CRUD + protections."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db


@pytest.fixture
def tenant():
    return Tenant.objects.create(
        name="T", slug="t-accounts",
        email="t@x.tn", phone="+216 22 300 300",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def admin_user(tenant):
    """Un platform admin (voit tous les users)."""
    return User.objects.create_user(
        email="super@x.tn", password="secret123",
        first_name="Super", last_name="Admin",
        phone="+216 99 300 001",
        is_platform_admin=True,
        is_staff=True,
        is_superuser=True,
    )


@pytest.fixture
def owner_user(tenant):
    """Un owner tenant-scopé (voit les users de son tenant)."""
    u = User.objects.create_user(
        email="owner@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 300 002",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant, is_active=True)
    return u


@pytest.fixture
def other_user(tenant):
    """Un user sans rôle — invisible pour owner_user."""
    return User.objects.create_user(
        email="other@x.tn", password="secret123",
        first_name="Other", last_name="B",
        phone="+216 99 300 003",
    )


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


class TestUserCRUD:

    def test_list_users_platform_admin_sees_all(
        self, client, admin_user, tenant, owner_user, other_user,
    ):
        _auth(client, admin_user, tenant.slug)
        resp = client.get("/api/v1/crm/users/")
        assert resp.status_code == 200
        emails = [u["email"] for u in resp.data["results"]]
        # Voit owner ET other (platform_admin)
        assert "owner@x.tn" in emails
        assert "other@x.tn" in emails

    def test_list_users_owner_sees_only_tenant(
        self, client, owner_user, tenant, other_user,
    ):
        _auth(client, owner_user, tenant.slug)
        resp = client.get("/api/v1/crm/users/")
        assert resp.status_code == 200
        emails = [u["email"] for u in resp.data["results"]]
        # Voit self + users avec rôle, PAS other_user
        assert "owner@x.tn" in emails
        assert "other@x.tn" not in emails

    def test_create_user_forces_non_admin_flags(
        self, client, owner_user, tenant,
    ):
        """Un user créé via API ne peut JAMAIS être superuser/platform_admin."""
        _auth(client, owner_user, tenant.slug)
        resp = client.post(
            "/api/v1/crm/users/",
            {
                "email": "new@x.tn",
                "first_name": "New",
                "last_name": "User",
                "phone": "+216 99 300 100",
                "password": "Str0ng!Pass2025",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        created = User.objects.get(email="new@x.tn")
        assert created.is_staff is False
        assert created.is_superuser is False
        assert created.is_platform_admin is False
        assert created.is_verified is False

    def test_me_endpoint(self, client, owner_user, tenant):
        _auth(client, owner_user, tenant.slug)
        resp = client.get("/api/v1/crm/users/me/")
        assert resp.status_code == 200
        assert resp.data["email"] == "owner@x.tn"

    def test_change_password_self(self, client, owner_user, tenant):
        _auth(client, owner_user, tenant.slug)
        resp = client.post(
            f"/api/v1/crm/users/{owner_user.pk}/change-password/",
            {
                "old_password": "secret123",
                "new_password": "N3w!Str0ng2025",
            },
            format="json",
        )
        assert resp.status_code == 200, resp.content
        owner_user.refresh_from_db()
        assert owner_user.check_password("N3w!Str0ng2025")

    def test_change_password_wrong_old(self, client, owner_user, tenant):
        _auth(client, owner_user, tenant.slug)
        resp = client.post(
            f"/api/v1/crm/users/{owner_user.pk}/change-password/",
            {
                "old_password": "wrong",
                "new_password": "N3w!Str0ng2025",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/crm/users/")
        assert resp.status_code == 401