"""Tests API categories — CRUD + isolation + hiérarchie."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.categories.models import Category
from apps.core.models import tenant_context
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
        phone="+216 22 120 120",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 120 120",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1",
            name={"fr": "Lac 1"},
            phone="+216 22 120 121",
            governorate="tunis",
            city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-cat@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="A",
        phone="+216 99 120 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-cat@x.tn",
        password="secret123",
        first_name="Cashier",
        last_name="A",
        phone="+216 99 120 002",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def cat_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Category.objects.create(
            name={"fr": "Gâteaux"},
            slug="gateaux",
        )


@pytest.fixture
def cat_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Category.objects.create(
            name={"fr": "Pâtisseries"},
            slug="patisseries",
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
class TestCategoryAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, cat_a, cat_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/catalog/categories/")
        assert resp.status_code == 200, resp.content
        slugs = [c["slug"] for c in resp.data["results"]]
        assert "gateaux" in slugs
        assert "patisseries" not in slugs

    def test_create_category(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/categories/",
            {
                "name": {"fr": "Mille-feuilles", "ar": "ميل فوي"},
                "slug": "mille-feuilles",
                "sort_order": 5,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert Category.unscoped_objects.filter(
            slug="mille-feuilles", tenant=tenant_a
        ).exists()

    def test_create_with_parent(
        self, client, owner_a, tenant_a, cat_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/categories/",
            {
                "name": {"fr": "Gâteaux d'anniversaire"},
                "slug": "gateaux-anniversaire",
                "parent": str(cat_a.pk),
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        child = Category.unscoped_objects.get(slug="gateaux-anniversaire")
        assert child.parent_id == cat_a.pk

    def test_create_duplicate_slug_fails(
        self, client, owner_a, tenant_a, cat_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/categories/",
            {
                "name": {"fr": "Duplicate"},
                "slug": "gateaux",  # déjà pris
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_update_category(self, client, owner_a, tenant_a, cat_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/catalog/categories/{cat_a.pk}/",
            {"name": {"fr": "Gâteaux & Tartes"}},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        cat_a.refresh_from_db()
        assert cat_a.name["fr"] == "Gâteaux & Tartes"

    def test_cannot_access_other_tenant_category(
        self, client, owner_a, tenant_a, cat_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/catalog/categories/{cat_b.pk}/")
        assert resp.status_code == 404

    def test_cannot_set_parent_from_other_tenant(
        self, client, owner_a, tenant_a, cat_b
    ):
        """Le queryset `parent` est tenant-scoped → 400 invalid pk."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/categories/",
            {
                "name": {"fr": "Hack"},
                "slug": "hack",
                "parent": str(cat_b.pk),  # autre tenant
            },
            format="json",
        )
        assert resp.status_code == 400
        assert not Category.unscoped_objects.filter(slug="hack").exists()

    def test_cannot_create_cycle(
        self, client, owner_a, tenant_a, cat_a
    ):
        """
        A (cat_a) → B (enfant de A) → tenter parent de A à B → refus.

        `Category.clean()` détecte le cycle via `_get_ancestors_ids()`.
        """
        _auth(client, owner_a, tenant_a.slug)
        # 1. Créer B enfant de A
        resp_b = client.post(
            "/api/v1/catalog/categories/",
            {
                "name": {"fr": "Enfant B"},
                "slug": "enfant-b",
                "parent": str(cat_a.pk),
            },
            format="json",
        )
        assert resp_b.status_code == 201, resp_b.content
        cat_b_id = resp_b.data["id"]

        # 2. Tenter de mettre parent de A à B (cycle A → B → A)
        resp = client.patch(
            f"/api/v1/catalog/categories/{cat_a.pk}/",
            {"parent": cat_b_id},
            format="json",
        )
        assert resp.status_code == 400, resp.content
        cat_a.refresh_from_db()
        assert cat_a.parent_id is None

    def test_create_without_name_fails(
        self, client, owner_a, tenant_a
    ):
        """`name` doit contenir au moins une langue."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/categories/",
            {"name": {}, "slug": "no-name"},
            format="json",
        )
        assert resp.status_code == 400

    def test_cashier_cannot_create_category(
        self, client, cashier_a, tenant_a
    ):
        """CASHIER n'a que categories.view → 403 sur create."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/categories/",
            {"name": {"fr": "Hack"}, "slug": "hack"},
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/catalog/categories/")
        assert resp.status_code == 401