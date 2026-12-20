"""Tests API fidélité — programmes, comptes, transactions, redeem."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.customers.models import Customer
from apps.loyalty.models import (
    LoyaltyAccount,
    LoyaltyProgram,
    LoyaltyTransaction,
)
from apps.permissions.models import Role, UserRole
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

# FIX: préfixe réel (apps/api/urls.py monte apps.loyalty.urls sous `marketing/`)
LOYALTY_BASE = "/api/v1/marketing"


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
        email="owner-loy@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 280 301",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-loy@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 280 302",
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
            tenant_id=tenant_a.id,
            first_name="Alice",
            last_name="Martin",
            phone="+216 99 280 311",
            email="alice@x.tn",
        )


@pytest.fixture
def customer_a2(tenant_a):
    with tenant_context(tenant_a.id):
        return Customer.objects.create(
            tenant_id=tenant_a.id,
            first_name="Bob",
            last_name="Bernard",
            phone="+216 99 280 312",
            email="bob@x.tn",
        )


@pytest.fixture
def customer_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Customer.objects.create(
            tenant_id=tenant_b.id,
            first_name="Charlie",
            last_name="Durand",
            phone="+216 99 280 313",
            email="charlie@x.tn",
        )


@pytest.fixture
def program_a(tenant_a):
    with tenant_context(tenant_a.id):
        return LoyaltyProgram.objects.create(
            tenant_id=tenant_a.id,
            name={"fr": "Programme A"},
            points_per_tnd=Decimal("10.00"),
            tnd_per_point=Decimal("0.0100"),
            min_redeem_points=100,
            is_active=True,
        )


@pytest.fixture
def program_b(tenant_b):
    with tenant_context(tenant_b.id):
        return LoyaltyProgram.objects.create(
            tenant_id=tenant_b.id,
            name={"fr": "Programme B"},
            points_per_tnd=Decimal("10.00"),
            tnd_per_point=Decimal("0.0100"),
            min_redeem_points=100,
            is_active=True,
        )


@pytest.fixture
def account_a(tenant_a, customer_a):
    with tenant_context(tenant_a.id):
        return LoyaltyAccount.objects.create(
            tenant_id=tenant_a.id,
            customer=customer_a,
            points_balance=500,
            lifetime_points=500,
            tier="silver",
        )


@pytest.fixture
def account_a2(tenant_a, customer_a2):
    with tenant_context(tenant_a.id):
        return LoyaltyAccount.objects.create(
            tenant_id=tenant_a.id,
            customer=customer_a2,
            points_balance=50,
            lifetime_points=50,
            tier="bronze",
        )


@pytest.fixture
def account_b(tenant_b, customer_b):
    with tenant_context(tenant_b.id):
        return LoyaltyAccount.objects.create(
            tenant_id=tenant_b.id,
            customer=customer_b,
            points_balance=100,
            lifetime_points=100,
            tier="bronze",
        )


@pytest.fixture
def transaction_a(tenant_a, account_a):
    with tenant_context(tenant_a.id):
        return LoyaltyTransaction.objects.create(
            tenant_id=tenant_a.id,
            account=account_a,
            transaction_type="earn",
            points_delta=500,
            balance_after=500,
            description="Initial earn",
        )


@pytest.fixture
def transaction_b(tenant_b, account_b):
    with tenant_context(tenant_b.id):
        return LoyaltyTransaction.objects.create(
            tenant_id=tenant_b.id,
            account=account_b,
            transaction_type="earn",
            points_delta=100,
            balance_after=100,
            description="Initial earn B",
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
# Tests — LoyaltyProgram
# ---------------------------------------------------------------------------
class TestLoyaltyProgramAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, program_a, program_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{LOYALTY_BASE}/loyalty-programs/")
        assert resp.status_code == 200, resp.content
        ids = [p["id"] for p in resp.data["results"]]
        assert str(program_a.id) in ids
        assert str(program_b.id) not in ids

    def test_cannot_retrieve_other_tenant_program(
        self, client, owner_a, tenant_a, program_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{LOYALTY_BASE}/loyalty-programs/{program_b.pk}/")
        assert resp.status_code == 404

    def test_create_program(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-programs/",
            {
                "name": {"fr": "Programme fidélité"},
                "points_per_tnd": "10.00",
                "tnd_per_point": "0.0100",
                "min_redeem_points": 100,
                "is_active": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["name"] == {"fr": "Programme fidélité"}
        assert LoyaltyProgram.unscoped_objects.filter(
            pk=resp.data["id"], tenant=tenant_a
        ).exists()

    def test_create_duplicate_program_fails(
        self, client, owner_a, tenant_a, program_a
    ):
        """Un seul programme par tenant → 400."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-programs/",
            {
                "name": {"fr": "Doublon"},
                "points_per_tnd": "10.00",
                "tnd_per_point": "0.0100",
                "min_redeem_points": 100,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_empty_name_fails(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-programs/",
            {
                "name": {},
                "points_per_tnd": "10.00",
                "tnd_per_point": "0.0100",
                "min_redeem_points": 100,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_update_program(self, client, owner_a, tenant_a, program_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{LOYALTY_BASE}/loyalty-programs/{program_a.pk}/",
            {"min_redeem_points": 200},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        program_a.refresh_from_db()
        assert program_a.min_redeem_points == 200

    def test_delete_program(self, client, owner_a, tenant_a, program_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(
            f"{LOYALTY_BASE}/loyalty-programs/{program_a.pk}/"
        )
        assert resp.status_code == 204, resp.content
        assert not LoyaltyProgram.unscoped_objects.filter(
            pk=program_a.pk
        ).exists()

    def test_cashier_can_view_programs(
        self, client, cashier_a, tenant_a, program_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{LOYALTY_BASE}/loyalty-programs/")
        assert resp.status_code == 200, resp.content

    def test_cashier_cannot_create_program(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-programs/",
            {
                "name": {"fr": "Hack"},
                "points_per_tnd": "10.00",
                "tnd_per_point": "0.0100",
                "min_redeem_points": 100,
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{LOYALTY_BASE}/loyalty-programs/")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Tests — LoyaltyAccount
# ---------------------------------------------------------------------------
class TestLoyaltyAccountAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, account_a, account_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{LOYALTY_BASE}/loyalty-accounts/")
        assert resp.status_code == 200, resp.content
        ids = [a["id"] for a in resp.data["results"]]
        assert str(account_a.id) in ids
        assert str(account_b.id) not in ids

    def test_cannot_retrieve_other_tenant_account(
        self, client, owner_a, tenant_a, account_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{LOYALTY_BASE}/loyalty-accounts/{account_b.pk}/")
        assert resp.status_code == 404

    def test_filter_by_tier(
        self, client, owner_a, tenant_a, account_a, account_a2
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{LOYALTY_BASE}/loyalty-accounts/?tier=silver")
        assert resp.status_code == 200, resp.content
        ids = [a["id"] for a in resp.data["results"]]
        assert str(account_a.id) in ids
        assert str(account_a2.id) not in ids

    def test_cashier_can_view_accounts(
        self, client, cashier_a, tenant_a, account_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{LOYALTY_BASE}/loyalty-accounts/")
        assert resp.status_code == 200, resp.content

    def test_owner_can_redeem(
        self, client, owner_a, tenant_a, account_a, program_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-accounts/{account_a.pk}/redeem/",
            {"points": 100, "description": "Test redeem"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["account"]["points_balance"] == 400
        assert resp.data["transaction"]["transaction_type"] == "redeem"
        assert resp.data["transaction"]["points_delta"] == -100
        assert resp.data["transaction"]["balance_after"] == 400

        account_a.refresh_from_db()
        assert account_a.points_balance == 400

    def test_cashier_can_redeem(
        self, client, cashier_a, tenant_a, account_a, program_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-accounts/{account_a.pk}/redeem/",
            {"points": 100},
            format="json",
        )
        assert resp.status_code == 200, resp.content

    def test_redeem_below_minimum_fails(
        self, client, owner_a, tenant_a, account_a, program_a
    ):
        """`program_a.min_redeem_points = 100` → 50 refusé."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-accounts/{account_a.pk}/redeem/",
            {"points": 50},
            format="json",
        )
        assert resp.status_code == 400
        assert "minimum" in str(resp.data).lower()

    def test_redeem_insufficient_balance_fails(
        self, client, owner_a, tenant_a, account_a2, program_a
    ):
        """`account_a2.points_balance = 50`, tentative 100 → insuffisant."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-accounts/{account_a2.pk}/redeem/",
            {"points": 100},
            format="json",
        )
        assert resp.status_code == 400
        assert "insuffisant" in str(resp.data).lower()

    def test_redeem_without_active_program_fails(
        self, client, owner_a, tenant_a, account_a
    ):
        """Sans `LoyaltyProgram` actif → 400."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-accounts/{account_a.pk}/redeem/",
            {"points": 100},
            format="json",
        )
        assert resp.status_code == 400
        assert "programme" in str(resp.data).lower()

    def test_redeem_with_zero_points_rejected_by_serializer(
        self, client, owner_a, tenant_a, account_a, program_a
    ):
        """`min_value=1` sur le serializer → 400 avant le service."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-accounts/{account_a.pk}/redeem/",
            {"points": 0},
            format="json",
        )
        assert resp.status_code == 400

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{LOYALTY_BASE}/loyalty-accounts/")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Tests — LoyaltyTransaction
# ---------------------------------------------------------------------------
class TestLoyaltyTransactionAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, transaction_a, transaction_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{LOYALTY_BASE}/loyalty-transactions/")
        assert resp.status_code == 200, resp.content
        ids = [t["id"] for t in resp.data["results"]]
        assert str(transaction_a.id) in ids
        assert str(transaction_b.id) not in ids

    def test_cannot_retrieve_other_tenant_transaction(
        self, client, owner_a, tenant_a, transaction_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"{LOYALTY_BASE}/loyalty-transactions/{transaction_b.pk}/"
        )
        assert resp.status_code == 404

    def test_filter_by_transaction_type(
        self, client, owner_a, tenant_a, account_a, transaction_a
    ):
        """Créer une 2e transaction (REDEEM) et filtrer dessus."""
        with tenant_context(tenant_a.id):
            redeem_tx = LoyaltyTransaction.objects.create(
                tenant_id=tenant_a.id,
                account=account_a,
                transaction_type="redeem",
                points_delta=-50,
                balance_after=450,
                description="Filter test",
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"{LOYALTY_BASE}/loyalty-transactions/?transaction_type=redeem"
        )
        assert resp.status_code == 200, resp.content
        ids = [t["id"] for t in resp.data["results"]]
        assert str(redeem_tx.id) in ids
        assert str(transaction_a.id) not in ids

    def test_cashier_can_view_transactions(
        self, client, cashier_a, tenant_a, transaction_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{LOYALTY_BASE}/loyalty-transactions/")
        assert resp.status_code == 200, resp.content

    def test_transactions_are_read_only(
        self, client, owner_a, tenant_a, transaction_a
    ):
        """Aucun POST/PATCH/DELETE n'est exposé → 405."""
        _auth(client, owner_a, tenant_a.slug)
        # POST
        resp = client.post(
            f"{LOYALTY_BASE}/loyalty-transactions/",
            {
                "account": str(transaction_a.account_id),
                "transaction_type": "earn",
                "points_delta": 100,
                "balance_after": 600,
            },
            format="json",
        )
        assert resp.status_code == 405, resp.content
        # DELETE
        resp = client.delete(
            f"{LOYALTY_BASE}/loyalty-transactions/{transaction_a.pk}/"
        )
        assert resp.status_code == 405, resp.content

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{LOYALTY_BASE}/loyalty-transactions/")
        assert resp.status_code == 401