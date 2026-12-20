"""Tests API purchases — CRUD + réception + isolation."""

from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.ingredients.models import Ingredient
from apps.permissions.models import Role, UserRole
from apps.purchases.models import Purchase, PurchaseItem
from apps.suppliers.models import Supplier
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def tenant_a():
    return Tenant.objects.create(
        name="Tenant A", slug="tenant-a",
        email="a@x.tn", phone="+216 22 270 270",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B", slug="tenant-b",
        email="b@x.tn", phone="+216 55 270 270",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 270 271",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 55 270 271",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-pur@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 270 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def inventory_manager_a(tenant_a):
    u = User.objects.create_user(
        email="inv-pur@x.tn", password="secret123",
        first_name="Inv", last_name="Manager",
        phone="+216 99 270 002",
    )
    role = Role.objects.get(code="INVENTORY_MANAGER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-pur@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 270 003",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def supplier_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Supplier.objects.create(
            name="Moulin du Cap",
            phone="+216 22 270 100",
        )


@pytest.fixture
def supplier_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Supplier.objects.create(
            name="Farine Express",
            phone="+216 55 270 100",
        )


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
def purchase_a(tenant_a, branch_a, supplier_a):
    with tenant_context(tenant_a.id):
        return Purchase.objects.create(
            tenant_id=tenant_a.id,
            branch_id=branch_a.id,
            supplier=supplier_a,
            purchase_number="PO-A-001",
            status="draft",
            order_date="2025-06-01",
        )


@pytest.fixture
def purchase_item_a(tenant_a, purchase_a, ingredient_a):
    with tenant_context(tenant_a.id):
        return PurchaseItem.objects.create(
            tenant_id=tenant_a.id,
            purchase=purchase_a,
            ingredient=ingredient_a,
            quantity_ordered=Decimal("10.000"),
            quantity_received=Decimal("0.000"),
            unit_cost=Decimal("2.500"),
            total_cost=Decimal("25.000"),
        )


@pytest.fixture
def purchase_b(tenant_b, branch_b, supplier_b):
    with tenant_context(tenant_b.id):
        return Purchase.objects.create(
            tenant_id=tenant_b.id,
            branch_id=branch_b.id,
            supplier=supplier_b,
            purchase_number="PO-B-001",
            status="draft",
            order_date="2025-06-01",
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
# Tests — CRUD
# ---------------------------------------------------------------------------
class TestPurchaseList:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, purchase_a, purchase_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/purchases/")
        assert resp.status_code == 200, resp.content
        nums = [p["purchase_number"] for p in resp.data["results"]]
        assert "PO-A-001" in nums
        assert "PO-B-001" not in nums

    def test_create_purchase_with_items(
        self, client, owner_a, tenant_a, branch_a, supplier_a,
        ingredient_a, ingredient_a2,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/purchases/",
            {
                "supplier": str(supplier_a.pk),
                "branch": str(branch_a.pk),
                "purchase_number": "PO-NEW-001",
                "order_date": "2025-06-01",
                "items": [
                    {
                        "ingredient": str(ingredient_a.pk),
                        "quantity_ordered": "10.000",
                        "unit_cost": "2.500",
                    },
                    {
                        "ingredient": str(ingredient_a2.pk),
                        "quantity_ordered": "5.000",
                        "unit_cost": "3.000",
                    },
                ],
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["subtotal"] == "40.000"
        assert resp.data["total_amount"] == "40.000"
        assert len(resp.data["items"]) == 2

    def test_create_duplicate_ingredient_fails(
        self, client, owner_a, tenant_a, branch_a, supplier_a, ingredient_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/purchases/",
            {
                "supplier": str(supplier_a.pk),
                "branch": str(branch_a.pk),
                "purchase_number": "PO-DUP-001",
                "order_date": "2025-06-01",
                "items": [
                    {
                        "ingredient": str(ingredient_a.pk),
                        "quantity_ordered": "10.000",
                        "unit_cost": "2.500",
                    },
                    {
                        "ingredient": str(ingredient_a.pk),
                        "quantity_ordered": "5.000",
                        "unit_cost": "2.500",
                    },
                ],
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_cannot_access_other_tenant(
        self, client, owner_a, tenant_a, purchase_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/ops/purchases/{purchase_b.pk}/")
        assert resp.status_code == 404

    def test_update_draft_ok(
        self, client, owner_a, tenant_a, purchase_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/ops/purchases/{purchase_a.pk}/",
            {"notes": "Urgent"},
            format="json",
        )
        assert resp.status_code == 200, resp.content

    def test_cannot_destroy_non_draft(
        self, client, owner_a, tenant_a, purchase_a
    ):
        purchase_a.transition_to("ordered")

        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"/api/v1/ops/purchases/{purchase_a.pk}/")
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests — transitions
# ---------------------------------------------------------------------------
class TestPurchaseTransitions:

    def test_order_draft(
        self, client, owner_a, tenant_a, purchase_a, purchase_item_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"/api/v1/ops/purchases/{purchase_a.pk}/order/")
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "ordered"

    def test_order_empty_purchase_fails(
        self, client, owner_a, tenant_a, purchase_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"/api/v1/ops/purchases/{purchase_a.pk}/order/")
        assert resp.status_code == 400

    def test_receive_partial(
        self, client, owner_a, tenant_a, purchase_a, purchase_item_a
    ):
        purchase_a.transition_to("ordered")

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/purchases/{purchase_a.pk}/receive/",
            {
                "items": [
                    {
                        "id": str(purchase_item_a.pk),
                        "quantity": "5.000",
                        "lot_number": "LOT-1",
                    }
                ]
            },
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "partially_received"
        purchase_item_a.refresh_from_db()
        assert purchase_item_a.quantity_received == Decimal("5.000")
        assert purchase_item_a.lot_number == "LOT-1"

    def test_receive_full(
        self, client, owner_a, tenant_a, purchase_a, purchase_item_a
    ):
        purchase_a.transition_to("ordered")

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/purchases/{purchase_a.pk}/receive/",
            {
                "items": [
                    {"id": str(purchase_item_a.pk), "quantity": "10.000"}
                ]
            },
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "received"
        purchase_item_a.refresh_from_db()
        assert purchase_item_a.quantity_received == Decimal("10.000")

    def test_receive_exceeds_ordered_fails(
        self, client, owner_a, tenant_a, purchase_a, purchase_item_a
    ):
        purchase_a.transition_to("ordered")

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/purchases/{purchase_a.pk}/receive/",
            {
                "items": [
                    {"id": str(purchase_item_a.pk), "quantity": "50.000"}
                ]
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_cancel(
        self, client, owner_a, tenant_a, purchase_a, purchase_item_a
    ):
        purchase_a.transition_to("ordered")

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/purchases/{purchase_a.pk}/cancel/",
            {"reason": "Fournisseur en rupture"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "cancelled"


# ---------------------------------------------------------------------------
# Tests — PurchaseItem CRUD
# ---------------------------------------------------------------------------
class TestPurchaseItem:

    def test_create_item_on_draft(
        self, client, owner_a, tenant_a, purchase_a, ingredient_a2
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/purchase-items/",
            {
                "purchase": str(purchase_a.pk),
                "ingredient": str(ingredient_a2.pk),
                "quantity_ordered": "3.000",
                "unit_cost": "4.000",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["total_cost"] == "12.000"
        purchase_a.refresh_from_db()
        assert purchase_a.subtotal == Decimal("12.000")

    def test_cannot_create_item_on_non_draft(
        self, client, owner_a, tenant_a, purchase_a, purchase_item_a, ingredient_a2
    ):
        purchase_a.transition_to("ordered")

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/purchase-items/",
            {
                "purchase": str(purchase_a.pk),
                "ingredient": str(ingredient_a2.pk),
                "quantity_ordered": "3.000",
                "unit_cost": "4.000",
            },
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests — permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_inventory_manager_can_create(
        self, client, inventory_manager_a, tenant_a, branch_a, supplier_a
    ):
        _auth(client, inventory_manager_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/purchases/",
            {
                "supplier": str(supplier_a.pk),
                "branch": str(branch_a.pk),
                "purchase_number": "PO-INV-001",
                "order_date": "2025-06-01",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content

    def test_cashier_cannot_view_purchases(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/purchases/")
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/ops/purchases/")
        assert resp.status_code == 401