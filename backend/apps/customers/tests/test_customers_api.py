"""Tests API customers — CRUD + isolation + RBAC."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.customers.models import Customer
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
        phone="+216 22 110 110",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 110 110",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1",
            name={"fr": "Lac 1"},
            phone="+216 22 110 111",
            governorate="tunis",
            city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-cust@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="A",
        phone="+216 99 110 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-cust@x.tn",
        password="secret123",
        first_name="Cashier",
        last_name="A",
        phone="+216 99 110 002",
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
            first_name="Jean",
            last_name="Dupont",
            phone="+216 22 110 201",
            email="jean@x.tn",
        )


@pytest.fixture
def customer_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Customer.objects.create(
            first_name="Marie",
            last_name="Curie",
            phone="+216 55 110 201",
            email="marie@x.tn",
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
class TestCustomerAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, customer_a, customer_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/crm/customers/")
        assert resp.status_code == 200, resp.content
        # FIX: `normalize_tunisian_phone` retire le préfixe +216 en DB
        phones = [c["phone"] for c in resp.data["results"]]
        assert "22110201" in phones
        assert "55110201" not in phones

    def test_create_customer(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/crm/customers/",
            {
                "first_name": "Alice",
                "last_name": "Martin",
                "phone": "+216 22 110 202",
                "email": "alice@x.tn",
                "accepts_marketing": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # FIX: phone normalisé → "22110202"
        assert Customer.unscoped_objects.filter(
            phone="22110202", tenant=tenant_a
        ).exists()

    def test_create_customer_with_linked_user(
        self, client, owner_a, tenant_a
    ):
        target = User.objects.create_user(
            email="alice-account@x.tn",
            password="secret123",
            first_name="Alice",
            last_name="A",
            phone="+216 99 110 003",
        )
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/crm/customers/",
            {
                "user": str(target.pk),
                "first_name": "Alice",
                "last_name": "Martin",
                "phone": "+216 22 110 203",
                # pas d'email → accepté (required=False)
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        cust = Customer.unscoped_objects.get(phone="22110203")
        assert cust.user_id == target.pk

    def test_create_duplicate_phone_fails(
        self, client, owner_a, tenant_a, customer_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/crm/customers/",
            {
                "first_name": "Duplicate",
                "phone": "+216 22 110 201",  # déjà pris
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_update_customer(
        self, client, owner_a, tenant_a, customer_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/crm/customers/{customer_a.pk}/",
            {"accepts_marketing": False},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        customer_a.refresh_from_db()
        assert customer_a.accepts_marketing is False

    def test_cannot_access_other_tenant_customer(
        self, client, owner_a, tenant_a, customer_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/crm/customers/{customer_b.pk}/")
        assert resp.status_code == 404

    def test_cashier_can_create_customer(
        self, client, cashier_a, tenant_a
    ):
        """CASHIER a customers.create dans le seed."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/crm/customers/",
            {
                "first_name": "POS",
                "last_name": "Customer",
                "phone": "+216 22 110 204",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content

    def test_cashier_cannot_delete_customer(
        self, client, cashier_a, tenant_a, customer_a
    ):
        """CASHIER n'a PAS customers.delete dans le seed → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.delete(f"/api/v1/crm/customers/{customer_a.pk}/")
        assert resp.status_code == 403
        assert Customer.unscoped_objects.filter(pk=customer_a.pk).exists()

    def test_orders_count_read_only(
        self, client, owner_a, tenant_a, customer_a
    ):
        """Les champs de cache ne peuvent pas être écrits via l'API."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/crm/customers/{customer_a.pk}/",
            {"orders_count": 9999, "total_spent": "99999.000"},
            format="json",
        )
        assert resp.status_code == 200
        customer_a.refresh_from_db()
        # Les champs sont ignorés (read_only)
        assert customer_a.orders_count == 0
        assert customer_a.total_spent == 0

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/crm/customers/")
        assert resp.status_code == 401