"""Tests API branches — CRUD + isolation + cohérence DeliveryZone."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch, DeliveryZone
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
        name="Tenant A",
        slug="tenant-a",
        email="a@x.tn",
        phone="+216 22 900 900",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 900 900",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-br@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="Branch",
        phone="+216 99 900 001",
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
            phone="+216 22 900 901",
            governorate="tunis",
            city="Tunis",
            address_line="Rue du Lac",
            is_main=True,
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1",
            name={"fr": "Menzah 1"},
            phone="+216 55 900 901",
            governorate="tunis",
            city="Tunis",
            address_line="Rue Menzah",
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
# Tests Branch
# ---------------------------------------------------------------------------
class TestBranchAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, branch_a, branch_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/branches/")
        assert resp.status_code == 200, resp.content
        codes = [b["code"] for b in resp.data["results"]]
        assert "LAC-1" in codes
        assert "MNZ-1" not in codes

    def test_create_branch(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/branches/",
            {
                "code": "NEW-1",
                "name": {"fr": "Nouvelle"},
                "phone": "+216 22 900 902",
                "governorate": "tunis",
                "city": "Tunis",
                "address_line": "Rue X",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert Branch.unscoped_objects.filter(
            code="NEW-1", tenant=tenant_a
        ).exists()

    def test_retrieve_branch(self, client, owner_a, tenant_a, branch_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/ops/branches/{branch_a.pk}/")
        assert resp.status_code == 200
        assert resp.data["code"] == "LAC-1"

    def test_update_branch(self, client, owner_a, tenant_a, branch_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/ops/branches/{branch_a.pk}/",
            {"city": "La Marsa"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        branch_a.refresh_from_db()
        assert branch_a.city == "La Marsa"

    def test_cannot_access_other_tenant_branch(
        self, client, owner_a, tenant_a, branch_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/ops/branches/{branch_b.pk}/")
        assert resp.status_code == 404

    def test_create_duplicate_code_fails(
        self, client, owner_a, tenant_a, branch_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/branches/",
            {
                "code": "LAC-1",  # déjà pris
                "name": {"fr": "Duplicate"},
                "phone": "+216 22 900 903",
                "governorate": "tunis",
                "city": "Tunis",
                "address_line": "X",
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/ops/branches/")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Tests DeliveryZone
# ---------------------------------------------------------------------------
class TestDeliveryZoneAPI:

    def test_create_zone(self, client, owner_a, tenant_a, branch_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/delivery-zones/",
            {
                "branch": str(branch_a.pk),
                "name": {"fr": "Zone Centre"},
                "governorate": "tunis",
                "delivery_fee": "7.000",
                "free_delivery_threshold": "50.000",
                "min_order_amount": "20.000",
                "estimated_minutes": 30,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert DeliveryZone.unscoped_objects.filter(
            branch=branch_a, governorate="tunis"
        ).exists()

    def test_cannot_create_zone_for_other_tenant_branch(
        self, client, owner_a, tenant_a, branch_b
    ):
        """Le queryset `branch` est tenant-scoped → 400 invalid pk."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/delivery-zones/",
            {
                "branch": str(branch_b.pk),
                "name": {"fr": "Hack"},
                "governorate": "tunis",
                "delivery_fee": "5.000",
            },
            format="json",
        )
        assert resp.status_code == 400
        # Assertion clé : pas de création cross-tenant
        assert not DeliveryZone.unscoped_objects.filter(
            branch=branch_b, name__fr="Hack"
        ).exists()

    def test_list_zones_scoped_to_tenant(
        self, client, owner_a, tenant_a, branch_a
    ):
        with tenant_context(tenant_a.id):
            DeliveryZone.objects.create(
                branch=branch_a,
                name={"fr": "Zone A"},
                governorate="tunis",
                delivery_fee="5.000",
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/delivery-zones/")
        assert resp.status_code == 200
        assert len(resp.data["results"]) >= 1

    def test_filter_zones_by_branch(
        self, client, owner_a, tenant_a, branch_a
    ):
        with tenant_context(tenant_a.id):
            DeliveryZone.objects.create(
                branch=branch_a,
                name={"fr": "Zone 1"},
                governorate="tunis",
                delivery_fee="5.000",
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"/api/v1/ops/delivery-zones/?branch={branch_a.pk}"
        )
        assert resp.status_code == 200
        # FIX: `resp.data` est Python (UUID objects) → on compare en str
        assert all(
            str(z["branch"]) == str(branch_a.pk)
            for z in resp.data["results"]
        )

    def test_free_threshold_below_fee_rejected(
        self, client, owner_a, tenant_a, branch_a
    ):
        """Cohérence seuil gratuité ≥ frais (validation serializer)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/delivery-zones/",
            {
                "branch": str(branch_a.pk),
                "name": {"fr": "Incohérent"},
                "governorate": "tunis",
                "delivery_fee": "10.000",
                "free_delivery_threshold": "5.000",  # < fee
                "estimated_minutes": 30,
            },
            format="json",
        )
        assert resp.status_code == 400