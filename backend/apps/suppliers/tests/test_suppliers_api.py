"""Tests API suppliers — CRUD + isolation + validation."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.suppliers.models import Supplier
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
        phone="+216 22 260 260",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 260 260",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1",
            name={"fr": "Lac 1"},
            phone="+216 22 260 261",
            governorate="tunis",
            city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-sup@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="A",
        phone="+216 99 260 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-sup@x.tn",
        password="secret123",
        first_name="Cashier",
        last_name="A",
        phone="+216 99 260 002",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def inventory_manager_a(tenant_a):
    u = User.objects.create_user(
        email="inv-mgr-sup@x.tn",
        password="secret123",
        first_name="Inv",
        last_name="Manager",
        phone="+216 99 260 003",
    )
    role = Role.objects.get(code="INVENTORY_MANAGER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def supplier_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Supplier.objects.create(
            name="Moulin du Cap",
            contact_name="M. Ben Salah",
            phone="+216 22 260 100",
            email="contact@moulin.tn",
            governorate="tunis",
            payment_terms_days=30,
        )


@pytest.fixture
def supplier_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Supplier.objects.create(
            name="Farine Express",
            phone="+216 55 260 100",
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
class TestSupplierAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, supplier_a, supplier_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/suppliers/")
        assert resp.status_code == 200, resp.content
        names = [s["name"] for s in resp.data["results"]]
        assert "Moulin du Cap" in names
        assert "Farine Express" not in names

    def test_create_supplier(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/suppliers/",
            {
                "name": "Nouveau Fournisseur",
                "phone": "+216 22 260 101",
                "email": "contact@new.tn",
                "governorate": "tunis",
                "payment_terms_days": 60,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert Supplier.unscoped_objects.filter(
            name="Nouveau Fournisseur", tenant=tenant_a
        ).exists()

    def test_create_minimal_supplier(self, client, owner_a, tenant_a):
        """Seuls name + phone sont requis."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/suppliers/",
            {
                "name": "Minimal",
                "phone": "+216 22 260 102",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content

    def test_create_duplicate_name_fails(
        self, client, owner_a, tenant_a, supplier_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/suppliers/",
            {
                "name": "Moulin du Cap",  # déjà pris
                "phone": "+216 22 260 103",
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_create_invalid_tax_id_fails(
        self, client, owner_a, tenant_a
    ):
        """Format MF invalide → 400 (validator du modèle)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/suppliers/",
            {
                "name": "Invalid MF",
                "phone": "+216 22 260 104",
                "tax_id": "not-a-valid-mf",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_valid_tax_id_normalized(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/suppliers/",
            {
                "name": "With MF",
                "phone": "+216 22 260 105",
                "tax_id": "1234567a/m/000",  # lowercase → UPPER
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        sup = Supplier.unscoped_objects.get(name="With MF")
        assert sup.tax_id == "1234567A/M/000"

    def test_update_supplier(self, client, owner_a, tenant_a, supplier_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/ops/suppliers/{supplier_a.pk}/",
            {"payment_terms_days": 45},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        supplier_a.refresh_from_db()
        assert supplier_a.payment_terms_days == 45

    def test_cannot_access_other_tenant_supplier(
        self, client, owner_a, tenant_a, supplier_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/ops/suppliers/{supplier_b.pk}/")
        assert resp.status_code == 404

    def test_cashier_cannot_view_suppliers(
        self, client, cashier_a, tenant_a
    ):
        """CASHIER n'a pas suppliers.* → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/suppliers/")
        assert resp.status_code == 403

    def test_inventory_manager_can_create(
        self, client, inventory_manager_a, tenant_a
    ):
        """INVENTORY_MANAGER a suppliers.create."""
        _auth(client, inventory_manager_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/suppliers/",
            {
                "name": "From Inv Manager",
                "phone": "+216 22 260 106",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content

    def test_filter_by_is_active(
        self, client, owner_a, tenant_a, supplier_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/suppliers/?is_active=true")
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 1

    def test_filter_by_governorate(
        self, client, owner_a, tenant_a, supplier_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/suppliers/?governorate=tunis")
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 1

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/ops/suppliers/")
        assert resp.status_code == 401