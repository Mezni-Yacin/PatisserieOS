"""Tests API production — statuts KDS + tâches + transitions."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.production.models import ProductionStatus, ProductionTask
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
        email="owner-prd@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 280 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def pastry_chef_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="chef-prd@x.tn", password="secret123",
        first_name="Chef", last_name="A",
        phone="+216 99 280 002",
    )
    role = Role.objects.get(code="PASTRY_CHEF", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-prd@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 280 003",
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
            base_price="12.000", tax_rate="19.00",
        )


@pytest.fixture
def category_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Category.objects.create(
            name={"fr": "Pâtisseries"}, slug="patisseries",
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
def initial_status_a(tenant_a):
    with tenant_context(tenant_a.id):
        return ProductionStatus.objects.create(
            tenant_id=tenant_a.id,
            code="pending",
            name={"fr": "En attente"},
            color="#6B7280",
            sort_order=1,
            is_initial=True,
        )


@pytest.fixture
def final_status_a(tenant_a):
    with tenant_context(tenant_a.id):
        return ProductionStatus.objects.create(
            tenant_id=tenant_a.id,
            code="done",
            name={"fr": "Terminé"},
            color="#10B981",
            sort_order=99,
            is_final=True,
        )


@pytest.fixture
def mid_status_a(tenant_a):
    with tenant_context(tenant_a.id):
        return ProductionStatus.objects.create(
            tenant_id=tenant_a.id,
            code="in_progress",
            name={"fr": "En cours"},
            color="#F59E0B",
            sort_order=50,
        )


@pytest.fixture
def initial_status_b(tenant_b):
    with tenant_context(tenant_b.id):
        return ProductionStatus.objects.create(
            tenant_id=tenant_b.id,
            code="pending",
            name={"fr": "En attente"},
            color="#6B7280",
            sort_order=1,
            is_initial=True,
        )


@pytest.fixture
def task_a(tenant_a, branch_a, product_a, initial_status_a):
    with tenant_context(tenant_a.id):
        return ProductionTask.objects.create(
            tenant_id=tenant_a.id,
            branch_id=branch_a.id,
            product=product_a,
            quantity=2,
            status=initial_status_a,
            priority="normal",
        )


@pytest.fixture
def task_b(tenant_b, branch_b, product_b, initial_status_b):
    with tenant_context(tenant_b.id):
        return ProductionTask.objects.create(
            tenant_id=tenant_b.id,
            branch_id=branch_b.id,
            product=product_b,
            quantity=1,
            status=initial_status_b,
            priority="low",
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
# Tests — ProductionStatus
# ---------------------------------------------------------------------------
class TestProductionStatusAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, initial_status_a, initial_status_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/production-statuses/")
        assert resp.status_code == 200, resp.content
        codes = [s["code"] for s in resp.data["results"]]
        assert "pending" in codes
        # Un seul statut `pending` vu par le tenant A (celui de B est filtré)
        assert len([c for c in codes if c == "pending"]) == 1

    def test_create_status(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/production-statuses/",
            {
                "code": "in_oven",
                "name": {"fr": "Au four"},
                "color": "#FF5722",
                "sort_order": 40,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert ProductionStatus.unscoped_objects.filter(
            code="in_oven", tenant=tenant_a
        ).exists()

    def test_duplicate_initial_fails(
        self, client, owner_a, tenant_a, initial_status_a
    ):
        """Impossible d'avoir 2 statuts initiaux par tenant."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/production-statuses/",
            {
                "code": "pending2",
                "name": {"fr": "En attente 2"},
                "color": "#6B7280",
                "sort_order": 2,
                "is_initial": True,
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_duplicate_final_fails(
        self, client, owner_a, tenant_a, final_status_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/production-statuses/",
            {
                "code": "done2",
                "name": {"fr": "Terminé 2"},
                "color": "#10B981",
                "sort_order": 100,
                "is_final": True,
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_invalid_color_fails(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/production-statuses/",
            {
                "code": "bad_color",
                "name": {"fr": "Couleur invalide"},
                "color": "red",
                "sort_order": 1,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_pastry_chef_cannot_manage_statuses(
        self, client, pastry_chef_a, tenant_a
    ):
        """PASTRY_CHEF n'a pas production.manage_statuses → 403."""
        _auth(client, pastry_chef_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/production-statuses/",
            {
                "code": "hack",
                "name": {"fr": "Hack"},
                "color": "#000000",
                "sort_order": 1,
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_cashier_cannot_view_statuses(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/production-statuses/")
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/ops/production-statuses/")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Tests — ProductionTask
# ---------------------------------------------------------------------------
class TestProductionTaskAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, task_a, task_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/production-tasks/")
        assert resp.status_code == 200, resp.content
        ids = [t["id"] for t in resp.data["results"]]
        assert str(task_a.id) in ids
        assert str(task_b.id) not in ids

    def test_create_task_with_branch(
        self, client, owner_a, tenant_a, branch_a, product_a,
        initial_status_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/production-tasks/",
            {
                "branch": str(branch_a.pk),
                "product": str(product_a.pk),
                "quantity": 3,
                "priority": "high",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # Statut initial auto-assigné
        assert resp.data["status"] == str(initial_status_a.pk)

    def test_create_task_without_status_requires_initial(
        self, client, owner_a, tenant_a, branch_a, product_a
    ):
        """Sans statut initial configuré → 400."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/production-tasks/",
            {
                "branch": str(branch_a.pk),
                "product": str(product_a.pk),
                "quantity": 1,
            },
            format="json",
        )
        assert resp.status_code == 400
        assert "initial" in str(resp.data).lower()

    def test_cannot_access_other_tenant_task(
        self, client, owner_a, tenant_a, task_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/ops/production-tasks/{task_b.pk}/")
        assert resp.status_code == 404

    def test_assign_chef(
        self, client, owner_a, tenant_a, task_a, pastry_chef_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/production-tasks/{task_a.pk}/assign/",
            {"chef": str(pastry_chef_a.pk)},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        task_a.refresh_from_db()
        assert task_a.assigned_chef_id == pastry_chef_a.pk

    def test_update_status_to_final(
        self, client, owner_a, tenant_a, task_a, final_status_a
    ):
        """Passage à un statut final → completed_at renseigné."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/production-tasks/{task_a.pk}/update-status/",
            {"status": str(final_status_a.pk)},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == str(final_status_a.pk)
        assert resp.data["completed_at"] is not None
        assert resp.data["started_at"] is not None

    def test_update_status_to_mid(
        self, client, owner_a, tenant_a, task_a, mid_status_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/production-tasks/{task_a.pk}/update-status/",
            {"status": str(mid_status_a.pk)},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == str(mid_status_a.pk)
        # completed_at reste NULL
        assert resp.data["completed_at"] is None

    def test_update_status_back_to_initial(
        self, client, owner_a, tenant_a, task_a, mid_status_a, initial_status_a
    ):
        """Retour au statut initial → efface started_at et completed_at."""
        # D'abord passer en mid
        task_a.status = mid_status_a
        task_a.started_at = timezone.now()
        task_a.save()
        assert task_a.started_at is not None

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/production-tasks/{task_a.pk}/update-status/",
            {"status": str(initial_status_a.pk)},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        task_a.refresh_from_db()
        assert task_a.started_at is None
        assert task_a.completed_at is None

    def test_pastry_chef_can_update_status(
        self, client, pastry_chef_a, tenant_a, task_a, mid_status_a
    ):
        """PASTRY_CHEF a production.update_status."""
        _auth(client, pastry_chef_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/production-tasks/{task_a.pk}/update-status/",
            {"status": str(mid_status_a.pk)},
            format="json",
        )
        assert resp.status_code == 200, resp.content

    def test_pastry_chef_cannot_assign(
        self, client, pastry_chef_a, tenant_a, task_a
    ):
        """PASTRY_CHEF n'a pas production.assign → 403."""
        _auth(client, pastry_chef_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/production-tasks/{task_a.pk}/assign/",
            {"chef": str(pastry_chef_a.pk)},
            format="json",
        )
        assert resp.status_code == 403

    def test_cashier_cannot_view_tasks(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/production-tasks/")
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/ops/production-tasks/")
        assert resp.status_code == 401