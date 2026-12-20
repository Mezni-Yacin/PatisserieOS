"""Tests API cash_register — CRUD caisses + sessions."""

from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.cash_register.models import CashRegister, CashSession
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
        name="Tenant A", slug="tenant-a",
        email="a@x.tn", phone="+216 22 230 230",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B", slug="tenant-b",
        email="b@x.tn", phone="+216 55 230 230",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 230 231",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 55 230 231",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-cash@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 230 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-cash@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 230 002",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def register_a(tenant_a, branch_a):
    with tenant_context(tenant_a.id):
        return CashRegister.objects.create(
            name="Caisse principale",
            code="CAISSE1",
            branch=branch_a,
        )


@pytest.fixture
def register_b(tenant_b, branch_b):
    with tenant_context(tenant_b.id):
        return CashRegister.objects.create(
            name="Caisse Menzah",
            code="CAISSE2",
            branch=branch_b,
        )


@pytest.fixture
def session_a(tenant_a, branch_a, register_a, owner_a):
    with tenant_context(tenant_a.id):
        return CashSession.objects.create(
            cash_register=register_a,
            branch=branch_a,
            opened_by=owner_a,
            status=CashSession.Status.OPEN,
            opening_balance=Decimal("100.000"),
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
# Tests — CashRegister CRUD
# ---------------------------------------------------------------------------
class TestCashRegisterAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, register_a, register_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/cash-registers/")
        assert resp.status_code == 200, resp.content
        codes = [r["code"] for r in resp.data["results"]]
        assert "CAISSE1" in codes
        assert "CAISSE2" not in codes

    def test_create_register(
        self, client, owner_a, tenant_a, branch_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/cash-registers/",
            {
                "branch": str(branch_a.pk),
                "name": "Caisse secondaire",
                "code": "caisse-2",  # lowercase → normalisé
                "hardware_id": "TERMINAL-002",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["code"] == "CAISSE-2"
        assert CashRegister.unscoped_objects.filter(
            code="CAISSE-2", tenant=tenant_a
        ).exists()

    def test_create_duplicate_code_fails(
        self, client, owner_a, tenant_a, branch_a, register_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/cash-registers/",
            {
                "branch": str(branch_a.pk),
                "name": "Duplicate",
                "code": "caisse1",  # → CAISSE1, déjà pris
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_cannot_use_branch_from_other_tenant(
        self, client, owner_a, tenant_a, branch_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/cash-registers/",
            {
                "branch": str(branch_b.pk),
                "name": "Hack",
                "code": "HACK-1",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_cashier_cannot_create_register(
        self, client, cashier_a, tenant_a, branch_a
    ):
        """CASHIER n'a pas cash.manage → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/cash-registers/",
            {
                "branch": str(branch_a.pk),
                "name": "Hack",
                "code": "HACK-2",
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_cashier_can_list_registers(
        self, client, cashier_a, tenant_a, register_a
    ):
        """CASHIER a cash.view."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/cash-registers/")
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Tests — Open session
# ---------------------------------------------------------------------------
class TestOpenSession:

    def test_open_session(
        self, client, owner_a, tenant_a, register_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/cash-registers/{register_a.pk}/open-session/",
            {"opening_balance": "100.000"},
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["status"] == "open"
        assert resp.data["opening_balance"] == "100.000"
        assert str(resp.data["opened_by"]) == str(owner_a.pk)

        # Vérifie en DB
        session = CashSession.unscoped_objects.get(
            cash_register=register_a, status="open"
        )
        assert session.opened_by_id == owner_a.pk

    def test_open_session_on_inactive_register_fails(
        self, client, owner_a, tenant_a, branch_a
    ):
        with tenant_context(tenant_a.id):
            inactive_register = CashRegister.objects.create(
                name="Inactive", code="INACTIVE",
                branch=branch_a, is_active=False,
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/cash-registers/{inactive_register.pk}/open-session/",
            {"opening_balance": "50.000"},
            format="json",
        )
        assert resp.status_code == 400

    def test_cannot_open_second_session(
        self, client, owner_a, tenant_a, register_a, session_a
    ):
        """Session déjà ouverte → 400."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/cash-registers/{register_a.pk}/open-session/",
            {"opening_balance": "50.000"},
            format="json",
        )
        assert resp.status_code == 400
        assert "déjà une session ouverte" in str(resp.data).lower()

    def test_cashier_can_open_session(
        self, client, cashier_a, tenant_a, register_a
    ):
        """CASHIER a cash.open."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/cash-registers/{register_a.pk}/open-session/",
            {"opening_balance": "100.000"},
            format="json",
        )
        assert resp.status_code == 201, resp.content


# ---------------------------------------------------------------------------
# Tests — Close session
# ---------------------------------------------------------------------------
class TestCloseSession:

    def test_close_session(
        self, client, owner_a, tenant_a, session_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/cash-sessions/{session_a.pk}/close/",
            {
                "actual_closing_balance": "150.000",
                "expected_closing_balance": "100.000",
                "notes": "RAS",
            },
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "closed"
        assert resp.data["actual_closing_balance"] == "150.000"
        assert resp.data["difference_amount"] == "50.000"
        assert resp.data["closed_at"] is not None
        assert str(resp.data["closed_by"]) == str(owner_a.pk)

    def test_close_without_expected_defaults_to_opening(
        self, client, owner_a, tenant_a, session_a
    ):
        """Sans expected_closing_balance → fallback opening_balance."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/cash-sessions/{session_a.pk}/close/",
            {"actual_closing_balance": "100.000"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        session_a.refresh_from_db()
        assert session_a.expected_closing_balance == Decimal("100.000")
        assert session_a.difference_amount == Decimal("0.000")

    def test_close_already_closed_fails(
        self, client, owner_a, tenant_a, session_a
    ):
        session_a.close(
            actual_closing_balance=Decimal("100.000"),
            closed_by=owner_a,
        )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/cash-sessions/{session_a.pk}/close/",
            {"actual_closing_balance": "120.000"},
            format="json",
        )
        assert resp.status_code == 400

    def test_cashier_can_close_session(
        self, client, cashier_a, tenant_a, session_a
    ):
        """CASHIER a cash.close."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/cash-sessions/{session_a.pk}/close/",
            {"actual_closing_balance": "100.000"},
            format="json",
        )
        assert resp.status_code == 200, resp.content


# ---------------------------------------------------------------------------
# Tests — List sessions
# ---------------------------------------------------------------------------
class TestCashSessionList:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, session_a,
        tenant_b, branch_b, register_b,
    ):
        with tenant_context(tenant_b.id):
            owner_b = User.objects.create_user(
                email="owner-b-cash@x.tn", password="x",
                first_name="Owner", last_name="B",
                phone="+216 55 230 002",
            )
            session_b = CashSession.objects.create(
                cash_register=register_b, branch=branch_b,
                opened_by=owner_b, status="open",
                opening_balance=Decimal("50.000"),
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/cash-sessions/")
        assert resp.status_code == 200, resp.content
        ids = [s["id"] for s in resp.data["results"]]
        assert str(session_a.id) in ids
        assert str(session_b.id) not in ids

    def test_cannot_access_other_tenant_session(
        self, client, owner_a, tenant_a,
        tenant_b, branch_b, register_b,
    ):
        with tenant_context(tenant_b.id):
            owner_b = User.objects.create_user(
                email="owner-b-cash2@x.tn", password="x",
                first_name="Owner", last_name="B",
                phone="+216 55 230 003",
            )
            session_b = CashSession.objects.create(
                cash_register=register_b, branch=branch_b,
                opened_by=owner_b, status="open",
                opening_balance=Decimal("50.000"),
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/sales/cash-sessions/{session_b.pk}/")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — read-only enforcement
# ---------------------------------------------------------------------------
class TestSessionReadOnly:

    def test_post_not_allowed(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/cash-sessions/",
            {},
            format="json",
        )
        assert resp.status_code == 405

    def test_patch_not_allowed(
        self, client, owner_a, tenant_a, session_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/sales/cash-sessions/{session_a.pk}/",
            {"opening_balance": "999.000"},
            format="json",
        )
        assert resp.status_code == 405


# ---------------------------------------------------------------------------
# Tests — permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/sales/cash-registers/")
        assert resp.status_code == 401