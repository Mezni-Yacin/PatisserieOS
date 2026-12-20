"""Tests API order_items — read-only + isolation + filtres."""

from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.customers.models import Customer
from apps.order_items.models import OrderItem
from apps.orders.models import Order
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
        name="Tenant A",
        slug="tenant-a",
        email="a@x.tn",
        phone="+216 22 190 190",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 190 190",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 190 191",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 55 190 191",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-oi@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 190 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-oi@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 190 002",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def customer_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Customer.objects.create(
            first_name="Jean", last_name="Dupont",
            phone="+216 22 190 100",
        )


@pytest.fixture
def customer_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Customer.objects.create(
            first_name="Marie", last_name="Curie",
            phone="+216 55 190 100",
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
            base_price="23.800",
            tax_rate="19.00",
        )


@pytest.fixture
def product_a2(tenant_a, category_a):
    with tenant_context(tenant_a.id):
        return Product.objects.create(
            category=category_a,
            name={"fr": "Éclair"},
            slug="eclair",
            base_price="10.000",
            tax_rate="19.00",
        )


@pytest.fixture
def product_b(tenant_b):
    with tenant_context(tenant_b.id):
        category = Category.objects.create(
            name={"fr": "Pâtisseries"}, slug="patisseries",
        )
        return Product.objects.create(
            category=category,
            name={"fr": "Baklava"},
            slug="baklava",
            base_price="8.000",
            tax_rate="19.00",
        )


def _make_order(tenant, branch, customer, order_number="ORD-OI-TEST-001"):
    """Crée une Order cohérente (respecte Order.clean())."""
    return Order.objects.create(
        tenant_id=tenant.id,
        branch_id=branch.id,
        order_number=order_number,
        customer=customer,
        source="web",
        order_type="pickup",
        status="pending",
        payment_status="unpaid",
        subtotal=Decimal("100.000"),
        discount_total=Decimal("0.000"),
        delivery_fee=Decimal("0.000"),
        tax_total=Decimal("19.000"),
        fiscal_stamp_amount=Decimal("1.000"),
        grand_total=Decimal("120.000"),
        deposit_required=Decimal("0.000"),
        deposit_paid=Decimal("0.000"),
    )


def _make_order_item(tenant, order, product, quantity=1, unit_price=Decimal("10.000")):
    """Crée un OrderItem cohérent (line_total = qty × price)."""
    return OrderItem.objects.create(
        tenant_id=tenant.id,
        order=order,
        product=product,
        quantity=quantity,
        unit_price=unit_price,
        customization_price=Decimal("0.000"),
        tax_rate=Decimal("19.00"),
        line_total=quantity * unit_price,
        product_name_snapshot=product.name,
        customization_data=[],
    )


@pytest.fixture
def order_with_items_a(tenant_a, branch_a, customer_a, product_a, product_a2):
    with tenant_context(tenant_a.id):
        order = _make_order(tenant_a, branch_a, customer_a)
        item1 = _make_order_item(
            tenant_a, order, product_a,
            quantity=2, unit_price=Decimal("23.800"),
        )
        item2 = _make_order_item(
            tenant_a, order, product_a2,
            quantity=1, unit_price=Decimal("10.000"),
        )
        return order, item1, item2


@pytest.fixture
def order_b(tenant_b, branch_b, customer_b, product_b):
    with tenant_context(tenant_b.id):
        order = _make_order(
            tenant_b, branch_b, customer_b, order_number="ORD-OI-B-001"
        )
        item = _make_order_item(
            tenant_b, order, product_b,
            quantity=1, unit_price=Decimal("8.000"),
        )
        return order, item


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
# Tests — lecture
# ---------------------------------------------------------------------------
class TestOrderItemList:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a,
        order_with_items_a, order_b,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/order-items/")
        assert resp.status_code == 200, resp.content
        ids = [i["id"] for i in resp.data["results"]]
        # Les 2 items de tenant_a présents, celui de tenant_b absent
        assert len(ids) == 2
        assert str(order_with_items_a[1].id) in ids
        assert str(order_with_items_a[2].id) in ids
        assert str(order_b[1].id) not in ids

    def test_retrieve_full_detail(
        self, client, owner_a, tenant_a, order_with_items_a
    ):
        order, item1, _ = order_with_items_a
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/sales/order-items/{item1.pk}/")
        assert resp.status_code == 200, resp.content
        assert str(resp.data["id"]) == str(item1.pk)
        assert resp.data["quantity"] == 2
        assert resp.data["line_total"] == "47.600"
        assert resp.data["product_name_snapshot"] == {"fr": "Mille-feuille"}
        assert resp.data["order_number"] == order.order_number

    def test_filter_by_order(
        self, client, owner_a, tenant_a, order_with_items_a
    ):
        order, _, _ = order_with_items_a
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"/api/v1/sales/order-items/?order={order.pk}"
        )
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 2

    def test_filter_by_product(
        self, client, owner_a, tenant_a, order_with_items_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"/api/v1/sales/order-items/?product={product_a.pk}"
        )
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 1
        assert resp.data["results"][0]["quantity"] == 2

    def test_cannot_access_other_tenant_item(
        self, client, owner_a, tenant_a, order_b
    ):
        _, item_b = order_b
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/sales/order-items/{item_b.pk}/")
        assert resp.status_code == 404

    def test_cashier_can_view(
        self, client, cashier_a, tenant_a, order_with_items_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/order-items/")
        assert resp.status_code == 200, resp.content


# ---------------------------------------------------------------------------
# Tests — read-only enforcement
# ---------------------------------------------------------------------------
class TestOrderItemReadOnly:

    def test_post_not_allowed(
        self, client, owner_a, tenant_a
    ):
        """POST → 405 (ReadOnlyModelViewSet)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/order-items/",
            {},
            format="json",
        )
        assert resp.status_code == 405

    def test_patch_not_allowed(
        self, client, owner_a, tenant_a, order_with_items_a
    ):
        """PATCH → 405."""
        _, item1, _ = order_with_items_a
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/sales/order-items/{item1.pk}/",
            {"quantity": 999},
            format="json",
        )
        assert resp.status_code == 405
        # L'item n'a pas été modifié
        item1.refresh_from_db()
        assert item1.quantity == 2

    def test_delete_not_allowed(
        self, client, owner_a, tenant_a, order_with_items_a
    ):
        """DELETE → 405."""
        _, item1, _ = order_with_items_a
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(
            f"/api/v1/sales/order-items/{item1.pk}/"
        )
        assert resp.status_code == 405
        # L'item existe toujours
        assert OrderItem.unscoped_objects.filter(pk=item1.pk).exists()


# ---------------------------------------------------------------------------
# Tests — permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/sales/order-items/")
        assert resp.status_code == 401