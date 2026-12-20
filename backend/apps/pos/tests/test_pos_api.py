"""Tests API pos — read-only + void/refund + isolation."""

import uuid
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.cash_register.models import CashRegister, CashSession
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.pos.models import POSSale, POSSaleItem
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
        email="a@x.tn", phone="+216 22 240 240",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B", slug="tenant-b",
        email="b@x.tn", phone="+216 55 240 240",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 240 241",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 55 240 241",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-pos@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 240 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-pos@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 240 002",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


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
            base_price="12.000",
            tax_rate="19.00",
        )


@pytest.fixture
def register_a(tenant_a, branch_a):
    with tenant_context(tenant_a.id):
        return CashRegister.objects.create(
            name="Caisse principale", code="CAISSE1", branch=branch_a,
        )


@pytest.fixture
def session_a(tenant_a, branch_a, register_a, owner_a):
    with tenant_context(tenant_a.id):
        return CashSession.objects.create(
            cash_register=register_a, branch=branch_a,
            opened_by=owner_a, status="open",
            opening_balance=Decimal("100.000"),
        )


@pytest.fixture
def sale_a(tenant_a, branch_a, session_a, cashier_a, product_a):
    #                                                       ^^^^^^^^^ injecté
    with tenant_context(tenant_a.id):
        sale = POSSale.objects.create(
            tenant_id=tenant_a.id,
            branch_id=branch_a.id,
            cash_session=session_a,
            cashier=cashier_a,
            sale_number="POS-TEST-001",
            status="completed",
            payment_method="cash",
            subtotal=Decimal("20.000"),
            discount_total=Decimal("0.000"),
            tax_total=Decimal("4.000"),
            grand_total=Decimal("24.000"),
            amount_tendered=Decimal("30.000"),
            change_due=Decimal("6.000"),
        )
        POSSaleItem.objects.create(
            tenant_id=tenant_a.id,
            pos_sale=sale,
            product=product_a,
            product_name_snapshot=product_a.name,
            quantity=2,
            unit_price=Decimal("12.000"),
            tax_rate=Decimal("19.00"),
            line_total=Decimal("24.000"),
        )
        return sale


@pytest.fixture
def sale_b(tenant_b, branch_b):
    with tenant_context(tenant_b.id):
        owner_b = User.objects.create_user(
            email="owner-b-pos@x.tn", password="x",
            first_name="Owner", last_name="B",
            phone="+216 55 240 002",
        )
        register_b = CashRegister.objects.create(
            name="Caisse B", code="CAISSEB", branch=branch_b,
        )
        session_b = CashSession.objects.create(
            cash_register=register_b, branch=branch_b,
            opened_by=owner_b, status="open",
            opening_balance=Decimal("100.000"),
        )
        return POSSale.objects.create(
            tenant_id=tenant_b.id,
            branch_id=branch_b.id,
            cash_session=session_b,
            cashier=owner_b,
            sale_number="POS-B-001",
            status="completed",
            payment_method="cash",
            subtotal=Decimal("10.000"),
            discount_total=Decimal("0.000"),
            tax_total=Decimal("2.000"),
            grand_total=Decimal("12.000"),
            amount_tendered=Decimal("12.000"),
            change_due=Decimal("0.000"),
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
# Tests — list/retrieve
# ---------------------------------------------------------------------------
class TestPOSSaleList:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, sale_a, sale_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/pos-sales/")
        assert resp.status_code == 200, resp.content
        nums = [s["sale_number"] for s in resp.data["results"]]
        assert "POS-TEST-001" in nums
        assert "POS-B-001" not in nums

    def test_retrieve_with_items(
        self, client, owner_a, tenant_a, sale_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/sales/pos-sales/{sale_a.pk}/")
        assert resp.status_code == 200, resp.content
        assert resp.data["sale_number"] == "POS-TEST-001"
        assert resp.data["grand_total"] == "24.000"
        assert len(resp.data["items"]) == 1
        assert resp.data["items"][0]["quantity"] == 2

    def test_cannot_access_other_tenant(
        self, client, owner_a, tenant_a, sale_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/sales/pos-sales/{sale_b.pk}/")
        assert resp.status_code == 404

    def test_cashier_can_view(
        self, client, cashier_a, tenant_a, sale_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/pos-sales/")
        assert resp.status_code == 200

    def test_filter_by_cash_session(
        self, client, owner_a, tenant_a, sale_a, session_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"/api/v1/sales/pos-sales/?cash_session={session_a.pk}"
        )
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 1


# ---------------------------------------------------------------------------
# Tests — read-only enforcement
# ---------------------------------------------------------------------------
class TestPOSSaleReadOnly:

    def test_post_not_allowed(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/pos-sales/",
            {},
            format="json",
        )
        assert resp.status_code == 405

    def test_patch_not_allowed(
        self, client, owner_a, tenant_a, sale_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/sales/pos-sales/{sale_a.pk}/",
            {"grand_total": "999.000"},
            format="json",
        )
        assert resp.status_code == 405
        sale_a.refresh_from_db()
        assert sale_a.grand_total == Decimal("24.000")

    def test_delete_not_allowed(
        self, client, owner_a, tenant_a, sale_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(
            f"/api/v1/sales/pos-sales/{sale_a.pk}/"
        )
        assert resp.status_code == 405
        assert POSSale.unscoped_objects.filter(pk=sale_a.pk).exists()


# ---------------------------------------------------------------------------
# Tests — void action
# ---------------------------------------------------------------------------
class TestPOSSaleVoid:

    def test_void_completed_sale(
        self, client, owner_a, tenant_a, sale_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/pos-sales/{sale_a.pk}/void/",
            {"reason": "Erreur de saisie"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "voided"
        # Montants remis à zéro
        assert resp.data["grand_total"] == "0.000"
        assert resp.data["subtotal"] == "0.000"
        assert resp.data["amount_tendered"] == "0.000"

    def test_void_without_reason_fails(
        self, client, owner_a, tenant_a, sale_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/pos-sales/{sale_a.pk}/void/",
            {},
            format="json",
        )
        assert resp.status_code == 400

    def test_void_already_voided_fails(
        self, client, owner_a, tenant_a, sale_a
    ):
        sale_a.transition_to("voided")

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/pos-sales/{sale_a.pk}/void/",
            {"reason": "Again"},
            format="json",
        )
        assert resp.status_code == 400

    def test_cashier_cannot_void(
        self, client, cashier_a, tenant_a, sale_a
    ):
        """CASHIER n'a pas pos.void dans le seed → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/pos-sales/{sale_a.pk}/void/",
            {"reason": "Test"},
            format="json",
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Tests — refund action
# ---------------------------------------------------------------------------
class TestPOSSaleRefund:

    def test_refund_completed_sale(
        self, client, owner_a, tenant_a, sale_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/pos-sales/{sale_a.pk}/refund/",
            {"reason": "Client mécontent"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "refunded"

    def test_refund_without_reason_ok(
        self, client, owner_a, tenant_a, sale_a
    ):
        """`reason` est optionnel pour refund."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/pos-sales/{sale_a.pk}/refund/",
            {},
            format="json",
        )
        assert resp.status_code == 200, resp.content

    def test_cashier_cannot_refund(
        self, client, cashier_a, tenant_a, sale_a
    ):
        """CASHIER n'a pas pos.refund dans le seed → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/pos-sales/{sale_a.pk}/refund/",
            {},
            format="json",
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Tests — POSSaleItem (read-only)
# ---------------------------------------------------------------------------
class TestPOSSaleItem:

    def test_list_items_scoped_to_tenant(
        self, client, owner_a, tenant_a, sale_a, sale_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/pos-items/")
        assert resp.status_code == 200, resp.content
        assert len(resp.data["results"]) == 1

    def test_filter_by_sale(
        self, client, owner_a, tenant_a, sale_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"/api/v1/sales/pos-items/?pos_sale={sale_a.pk}"
        )
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 1

    def test_post_not_allowed(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/pos-items/",
            {},
            format="json",
        )
        assert resp.status_code == 405


# ---------------------------------------------------------------------------
# Tests — permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/sales/pos-sales/")
        assert resp.status_code == 401