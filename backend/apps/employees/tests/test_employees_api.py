"""Tests API employees — CRUD + isolation + PIN."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.employees.models import Employee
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
        phone="+216 22 100 100",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 100 100",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-emp@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="A",
        phone="+216 99 100 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1",
            name={"fr": "Lac 1"},
            phone="+216 22 100 101",
            governorate="tunis",
            city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1",
            name={"fr": "Menzah"},
            phone="+216 55 100 101",
            governorate="tunis",
            city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def employee_user_a(tenant_a):
    """Un User cible pour l'employé."""
    return User.objects.create_user(
        email="emp1@x.tn",
        password="secret123",
        first_name="Emp",
        last_name="One",
        phone="+216 99 100 002",
    )


@pytest.fixture
def employee_a(tenant_a, employee_user_a, branch_a):
    with tenant_context(tenant_a.id):
        return Employee.objects.create(
            user=employee_user_a,
            branch=branch_a,
            employee_code="EMP001",
            job_title="Pâtissier",
            status=Employee.Status.ACTIVE,
        )


@pytest.fixture
def employee_b(tenant_b, branch_b):
    """Employé dans tenant_b (pour tests d'isolation)."""
    u = User.objects.create_user(
        email="emp-b@x.tn",
        password="secret123",
        first_name="Emp",
        last_name="B",
        phone="+216 55 100 002",
    )
    with tenant_context(tenant_b.id):
        return Employee.objects.create(
            user=u,
            branch=branch_b,
            employee_code="EMP-B01",
            job_title="Caissier",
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
class TestEmployeeAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, employee_a, employee_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/crm/employees/")
        assert resp.status_code == 200, resp.content
        codes = [e["employee_code"] for e in resp.data["results"]]
        assert "EMP001" in codes
        assert "EMP-B01" not in codes

    def test_create_employee(
        self, client, owner_a, tenant_a, branch_a
    ):
        target = User.objects.create_user(
            email="emp-new@x.tn",
            password="secret123",
            first_name="New",
            last_name="Emp",
            phone="+216 99 100 003",
        )
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/crm/employees/",
            {
                "user": str(target.pk),
                "branch": str(branch_a.pk),
                "employee_code": "EMP-NEW",
                "job_title": "Vendeur",
                "monthly_salary": "1500.000",
                "status": "active",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert Employee.unscoped_objects.filter(
            employee_code="EMP-NEW", tenant=tenant_a
        ).exists()
        # Vérifie que pos_pin_hash n'est jamais exposé
        assert "pos_pin_hash" not in resp.data

    def test_create_duplicate_code_fails(
        self, client, owner_a, tenant_a, employee_a
    ):
        target = User.objects.create_user(
            email="emp-dup@x.tn",
            password="secret123",
            first_name="Dup",
            last_name="X",
            phone="+216 99 100 004",
        )
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/crm/employees/",
            {
                "user": str(target.pk),
                "employee_code": "EMP001",  # déjà pris
                "job_title": "Autre",
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_update_employee(self, client, owner_a, tenant_a, employee_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/crm/employees/{employee_a.pk}/",
            {"job_title": "Chef pâtissier"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        employee_a.refresh_from_db()
        assert employee_a.job_title == "Chef pâtissier"

    def test_cannot_access_other_tenant_employee(
        self, client, owner_a, tenant_a, employee_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/crm/employees/{employee_b.pk}/")
        assert resp.status_code == 404

    def test_set_pin(self, client, owner_a, tenant_a, employee_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/crm/employees/{employee_a.pk}/set-pin/",
            {"pin": "1234"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        employee_a.refresh_from_db()
        assert employee_a.pos_pin_hash != ""
        assert employee_a.check_pos_pin("1234") is True

    def test_verify_pin_valid(self, client, owner_a, tenant_a, employee_a):
        employee_a.set_pos_pin("1234")
        employee_a.save(update_fields=["pos_pin_hash", "updated_at"])

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/crm/employees/{employee_a.pk}/verify-pin/",
            {"pin": "1234"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["valid"] is True

    def test_verify_pin_invalid(self, client, owner_a, tenant_a, employee_a):
        employee_a.set_pos_pin("1234")
        employee_a.save(update_fields=["pos_pin_hash", "updated_at"])

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/crm/employees/{employee_a.pk}/verify-pin/",
            {"pin": "9999"},
            format="json",
        )
        assert resp.status_code == 400
        assert resp.data["valid"] is False

    def test_set_pin_on_terminated_fails(
        self, client, owner_a, tenant_a, employee_a
    ):
        employee_a.status = Employee.Status.TERMINATED
        employee_a.save(update_fields=["status", "updated_at"])

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/crm/employees/{employee_a.pk}/set-pin/",
            {"pin": "1234"},
            format="json",
        )
        assert resp.status_code == 400

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/crm/employees/")
        assert resp.status_code == 401