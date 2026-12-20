"""Tests API QR codes — CRUD + scan + permissions."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.products.models import Product
from apps.qr_codes.models import QRCode
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

QR_BASE = "/api/v1/marketing/qr-codes"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def tenant_a():
    return Tenant.objects.create(
        name="Tenant A", slug="tenant-a",
        email="a@x.tn", phone="+216 22 280 280",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B", slug="tenant-b",
        email="b@x.tn", phone="+216 55 280 280",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 280 281",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 55 280 281",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-qr@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 280 401",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-qr@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 280 402",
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
def category_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Category.objects.create(
            name={"fr": "Autre"}, slug="autre",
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
def product_b(tenant_b, category_b):
    with tenant_context(tenant_b.id):
        return Product.objects.create(
            category=category_b,
            name={"fr": "Baklava"},
            slug="baklava",
            base_price="8.000", tax_rate="19.00",
        )


@pytest.fixture
def menu_qr_a(tenant_a, branch_a):
    with tenant_context(tenant_a.id):
        return QRCode.objects.create(
            tenant_id=tenant_a.id,
            branch_id=branch_a.id,
            code="MENU-001",
            qr_type="menu",
            label="Menu principal",
            target_url="https://example.com/menu/",
            is_active=True,
        )


@pytest.fixture
def table_qr_a(tenant_a, branch_a):
    with tenant_context(tenant_a.id):
        return QRCode.objects.create(
            tenant_id=tenant_a.id,
            branch_id=branch_a.id,
            code="TBL-T01",
            qr_type="table",
            label="Table 1",
            table_number="T1",
            target_url="https://example.com/table/T1",
            is_active=True,
        )


@pytest.fixture
def product_qr_a(tenant_a, branch_a, product_a):
    with tenant_context(tenant_a.id):
        return QRCode.objects.create(
            tenant_id=tenant_a.id,
            branch_id=branch_a.id,
            code="PRD-001",
            qr_type="product",
            label="Mille-feuille QR",
            product=product_a,
            target_url="https://example.com/product/mille-feuille/",
            is_active=True,
        )


@pytest.fixture
def menu_qr_b(tenant_b, branch_b):
    with tenant_context(tenant_b.id):
        return QRCode.objects.create(
            tenant_id=tenant_b.id,
            branch_id=branch_b.id,
            code="MENU-B01",
            qr_type="menu",
            label="Menu B",
            target_url="https://example.com/menu/",
            is_active=True,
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
# Tests — Lecture
# ---------------------------------------------------------------------------
class TestQRCodeReadAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, menu_qr_a, menu_qr_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{QR_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [q["id"] for q in resp.data["results"]]
        assert str(menu_qr_a.id) in ids
        assert str(menu_qr_b.id) not in ids

    def test_cannot_retrieve_other_tenant_qr(
        self, client, owner_a, tenant_a, menu_qr_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{QR_BASE}/{menu_qr_b.pk}/")
        assert resp.status_code == 404

    def test_filter_by_qr_type(
        self, client, owner_a, tenant_a, menu_qr_a, table_qr_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{QR_BASE}/?qr_type=table")
        assert resp.status_code == 200, resp.content
        ids = [q["id"] for q in resp.data["results"]]
        assert str(table_qr_a.id) in ids
        assert str(menu_qr_a.id) not in ids

    def test_filter_by_branch(
        self, client, owner_a, tenant_a, menu_qr_a, branch_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{QR_BASE}/?branch={branch_a.pk}")
        assert resp.status_code == 200, resp.content
        ids = [q["id"] for q in resp.data["results"]]
        assert str(menu_qr_a.id) in ids


# ---------------------------------------------------------------------------
# Tests — Création
# ---------------------------------------------------------------------------
class TestQRCodeCreateAPI:

    def test_create_menu_qr(self, client, owner_a, tenant_a, branch_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": "MENU-002",
                "qr_type": "menu",
                "label": "Menu secondaire",
                "target_url": "https://example.com/menu/2/",
                "branch": str(branch_a.pk),
                "is_active": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["code"] == "MENU-002"
        assert resp.data["qr_type"] == "menu"

    def test_create_table_qr(self, client, owner_a, tenant_a, branch_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": "TBL-T02",
                "qr_type": "table",
                "label": "Table 2",
                "table_number": "T2",
                "target_url": "https://example.com/table/T2",
                "branch": str(branch_a.pk),
                "is_active": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content

    def test_create_product_qr(
        self, client, owner_a, tenant_a, branch_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": "PRD-002",
                "qr_type": "product",
                "label": "Baklava QR",
                "product": str(product_a.pk),
                "target_url": "https://example.com/product/baklava/",
                "branch": str(branch_a.pk),
                "is_active": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content

    def test_create_code_is_uppercased(
        self, client, owner_a, tenant_a, branch_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": "menu-lower",
                "qr_type": "menu",
                "label": "Lower",
                "target_url": "https://example.com/menu/",
                "branch": str(branch_a.pk),
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["code"] == "MENU-LOWER"

    def test_create_table_without_table_number_fails(
        self, client, owner_a, tenant_a, branch_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": "TBL-NOTBL",
                "qr_type": "table",
                "label": "Table without number",
                "target_url": "https://example.com/table/",
                "branch": str(branch_a.pk),
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_table_without_branch_fails(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": "TBL-NOBR",
                "qr_type": "table",
                "label": "Table without branch",
                "table_number": "T9",
                "target_url": "https://example.com/table/T9",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_product_without_product_fails(
        self, client, owner_a, tenant_a, branch_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": "PRD-NOPRODUCT",
                "qr_type": "product",
                "label": "Product without product",
                "target_url": "https://example.com/product/x/",
                "branch": str(branch_a.pk),
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_menu_with_product_fails(
        self, client, owner_a, tenant_a, branch_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": "MENU-WITHPRD",
                "qr_type": "menu",
                "label": "Menu with product",
                "product": str(product_a.pk),
                "target_url": "https://example.com/menu/",
                "branch": str(branch_a.pk),
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_cross_tenant_product_fails(
        self, client, owner_a, tenant_a, branch_a, product_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": "PRD-CROSS",
                "qr_type": "product",
                "label": "Cross tenant",
                "product": str(product_b.pk),
                "target_url": "https://example.com/product/x/",
                "branch": str(branch_a.pk),
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_duplicate_code_fails(
        self, client, owner_a, tenant_a, branch_a, menu_qr_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": menu_qr_a.code,
                "qr_type": "menu",
                "label": "Duplicate",
                "target_url": "https://example.com/menu/",
                "branch": str(branch_a.pk),
            },
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests — Update / Delete
# ---------------------------------------------------------------------------
class TestQRCodeUpdateDeleteAPI:

    def test_update_is_active(
        self, client, owner_a, tenant_a, menu_qr_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{QR_BASE}/{menu_qr_a.pk}/",
            {"is_active": False},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        menu_qr_a.refresh_from_db()
        assert menu_qr_a.is_active is False

    def test_cannot_update_other_tenant_qr(
        self, client, owner_a, tenant_a, menu_qr_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{QR_BASE}/{menu_qr_b.pk}/",
            {"is_active": False},
            format="json",
        )
        assert resp.status_code == 404

    def test_delete_qr(self, client, owner_a, tenant_a, menu_qr_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"{QR_BASE}/{menu_qr_a.pk}/")
        assert resp.status_code == 204, resp.content
        assert not QRCode.unscoped_objects.filter(pk=menu_qr_a.pk).exists()


# ---------------------------------------------------------------------------
# Tests — Action scan
# ---------------------------------------------------------------------------
class TestQRCodeScanAPI:

    def test_scan_increments_scan_count(
        self, client, owner_a, tenant_a, menu_qr_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        assert menu_qr_a.scan_count == 0
        resp = client.post(f"{QR_BASE}/{menu_qr_a.pk}/scan/")
        assert resp.status_code == 200, resp.content
        assert resp.data["scan_count"] == 1
        menu_qr_a.refresh_from_db()
        assert menu_qr_a.scan_count == 1

    def test_scan_is_atomic(
        self, client, owner_a, tenant_a, menu_qr_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        client.post(f"{QR_BASE}/{menu_qr_a.pk}/scan/")
        client.post(f"{QR_BASE}/{menu_qr_a.pk}/scan/")
        menu_qr_a.refresh_from_db()
        assert menu_qr_a.scan_count == 2

    def test_scan_other_tenant_qr_returns_404(
        self, client, owner_a, tenant_a, menu_qr_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"{QR_BASE}/{menu_qr_b.pk}/scan/")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — Permissions
# ---------------------------------------------------------------------------
class TestQRCodePermissions:

    def test_cashier_can_view_qrs(
        self, client, cashier_a, tenant_a, menu_qr_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{QR_BASE}/")
        assert resp.status_code == 200, resp.content

    def test_cashier_cannot_create_qr(
        self, client, cashier_a, tenant_a, branch_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{QR_BASE}/",
            {
                "code": "HACK-QR",
                "qr_type": "menu",
                "label": "Hack",
                "target_url": "https://example.com/menu/",
                "branch": str(branch_a.pk),
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{QR_BASE}/")
        assert resp.status_code == 401