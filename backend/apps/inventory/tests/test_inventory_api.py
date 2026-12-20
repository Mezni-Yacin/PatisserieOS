"""Tests API inventory — CRUD items, adjust, waste, movements, recipes."""

from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.ingredients.models import Ingredient
from apps.inventory.models import InventoryItem, Recipe, RecipeItem, StockMovement
from apps.permissions.models import Role, UserRole
from apps.products.models import Product
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def tenant_a():
    return Tenant.objects.create(
        name="Tenant A", slug="tenant-a",
        email="a@x.tn", phone="+216 22 250 250",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B", slug="tenant-b",
        email="b@x.tn", phone="+216 55 250 250",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 250 251",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 55 250 251",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-inv@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 250 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-inv@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 250 002",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def inventory_manager_a(tenant_a):
    u = User.objects.create_user(
        email="inv-mgr@x.tn", password="secret123",
        first_name="Inv", last_name="Manager",
        phone="+216 99 250 003",
    )
    role = Role.objects.get(code="INVENTORY_MANAGER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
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
def ingredient_a2(tenant_a):
    with tenant_context(tenant_a.id):
        return Ingredient.objects.create(
            sku="SUGAR-1",
            name={"fr": "Sucre"},
            unit="kg",
            average_unit_cost="3.000",
        )


@pytest.fixture
def ingredient_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Ingredient.objects.create(
            sku="BUTTER-B",
            name={"fr": "Beurre"},
            unit="kg",
            average_unit_cost="12.000",
        )


@pytest.fixture
def item_a(tenant_a, branch_a, ingredient_a):
    with tenant_context(tenant_a.id):
        return InventoryItem.objects.create(
            tenant_id=tenant_a.id,
            branch=branch_a,
            ingredient=ingredient_a,
            quantity_on_hand=Decimal("100.000"),
            unit_cost=Decimal("2.500"),
            lot_number="LOT-A1",
        )


@pytest.fixture
def item_a2(tenant_a, branch_a, ingredient_a2):
    with tenant_context(tenant_a.id):
        return InventoryItem.objects.create(
            tenant_id=tenant_a.id,
            branch=branch_a,
            ingredient=ingredient_a2,
            quantity_on_hand=Decimal("50.000"),
            unit_cost=Decimal("3.000"),
            lot_number="LOT-S1",
        )


@pytest.fixture
def item_b(tenant_b, branch_b, ingredient_b):
    with tenant_context(tenant_b.id):
        return InventoryItem.objects.create(
            tenant_id=tenant_b.id,
            branch=branch_b,
            ingredient=ingredient_b,
            quantity_on_hand=Decimal("200.000"),
            unit_cost=Decimal("12.000"),
            lot_number="LOT-B1",
        )


@pytest.fixture
def category_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Category.objects.create(
            name={"fr": "Gâteaux"}, slug="gateaux",
        )


@pytest.fixture
def product_a(tenant_a, category_a):
    with tenant_context(tenant_a.id):
        return Product.objects.create(
            category=category_a,
            name={"fr": "Mille-feuille"},
            slug="mille-feuille",
            base_price="12.000", tax_rate="19.00",
        )


@pytest.fixture
def recipe_a(tenant_a, product_a):
    with tenant_context(tenant_a.id):
        return Recipe.objects.create(
            tenant_id=tenant_a.id,
            product=product_a,
            name="Recette mille-feuille",
            yield_quantity=Decimal("1.000"),
        )


@pytest.fixture
def recipe_item_a(tenant_a, recipe_a, ingredient_a):
    with tenant_context(tenant_a.id):
        return RecipeItem.objects.create(
            tenant_id=tenant_a.id,
            recipe=recipe_a,
            ingredient=ingredient_a,
            quantity=Decimal("0.500"),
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
# Tests InventoryItem
# ---------------------------------------------------------------------------
class TestInventoryItemAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, item_a, item_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/inventory-items/")
        assert resp.status_code == 200, resp.content
        lots = [i["lot_number"] for i in resp.data["results"]]
        assert "LOT-A1" in lots
        assert "LOT-B1" not in lots

    def test_create_item(self, client, owner_a, tenant_a, branch_a, ingredient_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/inventory-items/",
            {
                "branch": str(branch_a.pk),
                "ingredient": str(ingredient_a.pk),
                "unit_cost": "2.500",
                "lot_number": "LOT-NEW",
                "reorder_level": "10.000",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # quantity_on_hand démarre à 0 (read_only)
        assert resp.data["quantity_on_hand"] == "0.000"
        assert resp.data["lot_number"] == "LOT-NEW"

    def test_create_duplicate_lot_fails(
        self, client, owner_a, tenant_a, branch_a, ingredient_a, item_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/inventory-items/",
            {
                "branch": str(branch_a.pk),
                "ingredient": str(ingredient_a.pk),
                "lot_number": "LOT-A1",  # déjà pris
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_update_item(self, client, owner_a, tenant_a, item_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/ops/inventory-items/{item_a.pk}/",
            {"reorder_level": "20.000"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        item_a.refresh_from_db()
        assert item_a.reorder_level == Decimal("20.000")

    def test_cannot_access_other_tenant_item(
        self, client, owner_a, tenant_a, item_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/ops/inventory-items/{item_b.pk}/")
        assert resp.status_code == 404

    def test_adjust_increases_stock(
        self, client, owner_a, tenant_a, item_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/inventory-items/{item_a.pk}/adjust/",
            {"new_quantity": "150.000", "reason": "Inventaire physique"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["item"]["quantity_on_hand"] == "150.000"
        assert resp.data["movement"]["movement_type"] == "adjustment"
        assert resp.data["movement"]["quantity_delta"] == "50.000"
        assert resp.data["movement"]["balance_after"] == "150.000"

        item_a.refresh_from_db()
        assert item_a.quantity_on_hand == Decimal("150.000")

    def test_adjust_decreases_stock(
        self, client, owner_a, tenant_a, item_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/inventory-items/{item_a.pk}/adjust/",
            {"new_quantity": "80.000", "reason": "Recomptage"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["item"]["quantity_on_hand"] == "80.000"
        assert resp.data["movement"]["quantity_delta"] == "-20.000"

    def test_adjust_no_change_fails(
        self, client, owner_a, tenant_a, item_a
    ):
        """new_quantity == current → 400 (delta = 0)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/inventory-items/{item_a.pk}/adjust/",
            {"new_quantity": "100.000", "reason": "Inutile"},
            format="json",
        )
        assert resp.status_code == 400

    def test_waste_decreases_stock(
        self, client, owner_a, tenant_a, item_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/inventory-items/{item_a.pk}/waste/",
            {"quantity": "5.000", "reason": "Périmé"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["item"]["quantity_on_hand"] == "95.000"
        assert resp.data["movement"]["movement_type"] == "waste"
        assert resp.data["movement"]["quantity_delta"] == "-5.000"

    def test_waste_exceeding_stock_fails(
        self, client, owner_a, tenant_a, item_a
    ):
        """waste > stock → 400 (OutOfStockError)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/inventory-items/{item_a.pk}/waste/",
            {"quantity": "500.000", "reason": "Trop"},
            format="json",
        )
        assert resp.status_code == 400

    def test_destroy_item_with_movements_fails(
        self, client, owner_a, tenant_a, item_a
    ):
        # Crée un mouvement
        _auth(client, owner_a, tenant_a.slug)
        client.post(
            f"/api/v1/ops/inventory-items/{item_a.pk}/waste/",
            {"quantity": "1.000", "reason": "Test"},
            format="json",
        )

        resp = client.delete(f"/api/v1/ops/inventory-items/{item_a.pk}/")
        assert resp.status_code == 400
        assert InventoryItem.unscoped_objects.filter(pk=item_a.pk).exists()

    def test_cashier_cannot_view_inventory(
        self, client, cashier_a, tenant_a, item_a
    ):
        """CASHIER n'a pas inventory.view → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/inventory-items/")
        assert resp.status_code == 403

    def test_inventory_manager_can_adjust(
        self, client, inventory_manager_a, tenant_a, item_a
    ):
        """INVENTORY_MANAGER a inventory.adjust."""
        _auth(client, inventory_manager_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/inventory-items/{item_a.pk}/adjust/",
            {"new_quantity": "120.000", "reason": "Test"},
            format="json",
        )
        assert resp.status_code == 200, resp.content


# ---------------------------------------------------------------------------
# Tests StockMovement
# ---------------------------------------------------------------------------
class TestStockMovementAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, item_a
    ):
        # Crée 1 mouvement
        _auth(client, owner_a, tenant_a.slug)
        client.post(
            f"/api/v1/ops/inventory-items/{item_a.pk}/waste/",
            {"quantity": "1.000", "reason": "Test"},
            format="json",
        )

        resp = client.get("/api/v1/ops/stock-movements/")
        assert resp.status_code == 200, resp.content
        assert len(resp.data["results"]) == 1
        assert resp.data["results"][0]["movement_type"] == "waste"

    def test_filter_by_item(
        self, client, owner_a, tenant_a, item_a, item_a2
    ):
        _auth(client, owner_a, tenant_a.slug)
        client.post(
            f"/api/v1/ops/inventory-items/{item_a.pk}/waste/",
            {"quantity": "1.000", "reason": "Test"},
            format="json",
        )

        resp = client.get(
            f"/api/v1/ops/stock-movements/?inventory_item={item_a.pk}"
        )
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 1

    def test_post_not_allowed(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/stock-movements/",
            {},
            format="json",
        )
        assert resp.status_code == 405


# ---------------------------------------------------------------------------
# Tests Recipe
# ---------------------------------------------------------------------------
class TestRecipeAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, recipe_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/recipes/")
        assert resp.status_code == 200, resp.content
        assert len(resp.data["results"]) == 1

    def test_create_recipe(
        self, client, owner_a, tenant_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/recipes/",
            {
                "product": str(product_a.pk),
                "name": "Recette test",
                "yield_quantity": "2.000",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # product_a a déjà une recette (recipe_a fixture) → mais le test
        # ici n'a pas recipe_a. Vérifie en DB.
        assert Recipe.unscoped_objects.filter(
            name="Recette test", tenant=tenant_a
        ).exists()

    def test_create_duplicate_recipe_fails(
        self, client, owner_a, tenant_a, product_a, recipe_a
    ):
        """1 recette par produit (sans variante) — la 2ᵉ échoue."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/recipes/",
            {
                "product": str(product_a.pk),
                "name": "Duplicate",
                "yield_quantity": "1.000",
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_retrieve_with_items(
        self, client, owner_a, tenant_a, recipe_a, recipe_item_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/ops/recipes/{recipe_a.pk}/")
        assert resp.status_code == 200, resp.content
        assert len(resp.data["items"]) == 1
        assert resp.data["items"][0]["quantity"] == "0.500"


# ---------------------------------------------------------------------------
# Tests RecipeItem
# ---------------------------------------------------------------------------
class TestRecipeItemAPI:

    def test_create_recipe_item(
        self, client, owner_a, tenant_a, recipe_a, ingredient_a2
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/recipe-items/",
            {
                "recipe": str(recipe_a.pk),
                "ingredient": str(ingredient_a2.pk),
                "quantity": "0.250",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert RecipeItem.unscoped_objects.filter(
            recipe=recipe_a, ingredient=ingredient_a2
        ).exists()

    def test_duplicate_ingredient_fails(
        self, client, owner_a, tenant_a, recipe_a, recipe_item_a, ingredient_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/recipe-items/",
            {
                "recipe": str(recipe_a.pk),
                "ingredient": str(ingredient_a.pk),  # déjà dans recipe_item_a
                "quantity": "0.100",
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_cannot_use_cross_tenant_ingredient(
        self, client, owner_a, tenant_a, recipe_a, ingredient_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/recipe-items/",
            {
                "recipe": str(recipe_a.pk),
                "ingredient": str(ingredient_b.pk),
                "quantity": "0.100",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_update_recipe_item(
        self, client, owner_a, tenant_a, recipe_item_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/ops/recipe-items/{recipe_item_a.pk}/",
            {"quantity": "0.750"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        recipe_item_a.refresh_from_db()
        assert recipe_item_a.quantity == Decimal("0.750")


# ---------------------------------------------------------------------------
# Tests permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/ops/inventory-items/")
        assert resp.status_code == 401