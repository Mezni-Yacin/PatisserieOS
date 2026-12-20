"""Tests API ingredients — CRUD + isolation + validation."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.ingredients.models import Ingredient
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
        phone="+216 22 130 130",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 130 130",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1",
            name={"fr": "Lac 1"},
            phone="+216 22 130 131",
            governorate="tunis",
            city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-ing@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="A",
        phone="+216 99 130 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-ing@x.tn",
        password="secret123",
        first_name="Cashier",
        last_name="A",
        phone="+216 99 130 002",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def pastry_chef_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="chef-ing@x.tn",
        password="secret123",
        first_name="Chef",
        last_name="A",
        phone="+216 99 130 003",
    )
    role = Role.objects.get(code="PASTRY_CHEF", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def ingredient_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Ingredient.objects.create(
            sku="FLOUR-1",
            name={"fr": "Farine"},
            unit="kg",
            average_unit_cost="2.500",
        )


@pytest.fixture
def ingredient_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Ingredient.objects.create(
            sku="SUGAR-1",
            name={"fr": "Sucre"},
            unit="kg",
            average_unit_cost="3.000",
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
class TestIngredientAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, ingredient_a, ingredient_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/catalog/ingredients/")
        assert resp.status_code == 200, resp.content
        skus = [i["sku"] for i in resp.data["results"]]
        assert "FLOUR-1" in skus
        assert "SUGAR-1" not in skus

    def test_create_ingredient(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/ingredients/",
            {
                "sku": "butter-1",
                "name": {"fr": "Beurre", "ar": "زبدة"},
                "unit": "kg",
                "average_unit_cost": "12.500",
                "allergen_info": ["lactose"],
                "shelf_life_days": 60,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # SKU normalisé en DB
        assert Ingredient.unscoped_objects.filter(
            sku="BUTTER-1", tenant=tenant_a
        ).exists()

    def test_sku_normalized_uppercase(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/ingredients/",
            {
                "sku": "  pistache-1  ",
                "name": {"fr": "Pistache"},
                "unit": "g",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        ing = Ingredient.unscoped_objects.get(sku="PISTACHE-1")
        assert ing.sku == "PISTACHE-1"

    def test_create_duplicate_sku_fails(
        self, client, owner_a, tenant_a, ingredient_a
    ):
        """SKU normalisé UPPER → duplicate détecté même en lowercase."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/ingredients/",
            {
                "sku": "flour-1",  # devient FLOUR-1 → duplicate
                "name": {"fr": "Duplicate"},
                "unit": "kg",
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_update_ingredient(
        self, client, owner_a, tenant_a, ingredient_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/catalog/ingredients/{ingredient_a.pk}/",
            {"average_unit_cost": "3.200"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        ingredient_a.refresh_from_db()
        assert str(ingredient_a.average_unit_cost) == "3.200"

    def test_cannot_access_other_tenant_ingredient(
        self, client, owner_a, tenant_a, ingredient_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/catalog/ingredients/{ingredient_b.pk}/")
        assert resp.status_code == 404

    def test_allergen_duplicates_rejected(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/ingredients/",
            {
                "sku": "TEST-ALL",
                "name": {"fr": "Test"},
                "unit": "kg",
                "allergen_info": ["gluten", "gluten"],  # duplicate
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_allergen_empty_string_rejected(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/ingredients/",
            {
                "sku": "TEST-EMPTY",
                "name": {"fr": "Test"},
                "unit": "kg",
                "allergen_info": ["gluten", ""],  # empty
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_name_without_language_fails(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/ingredients/",
            {
                "sku": "TEST-NONAME",
                "name": {},
                "unit": "kg",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_cashier_cannot_view_ingredients(
        self, client, cashier_a, tenant_a
    ):
        """CASHIER n'a PAS ingredients.view dans le seed → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/catalog/ingredients/")
        assert resp.status_code == 403

    def test_pastry_chef_can_view_but_not_create(
        self, client, pastry_chef_a, tenant_a
    ):
        """PASTRY_CHEF a ingredients.view mais PAS ingredients.create."""
        _auth(client, pastry_chef_a, tenant_a.slug)

        # Peut lister
        resp = client.get("/api/v1/catalog/ingredients/")
        assert resp.status_code == 200

        # Ne peut PAS créer
        resp = client.post(
            "/api/v1/catalog/ingredients/",
            {
                "sku": "HACK-1",
                "name": {"fr": "Hack"},
                "unit": "kg",
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/catalog/ingredients/")
        assert resp.status_code == 401