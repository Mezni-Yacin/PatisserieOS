"""Tests API coupons — CRUD + validation + permissions."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.coupons.models import Coupon
from apps.permissions.models import Role, UserRole
from apps.promotions.models import Promotion
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

# FIX: préfixe réel (apps/api/urls.py monte apps.coupons.urls sous `marketing/`)
COUPONS_BASE = "/api/v1/marketing/coupons"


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
        email="owner-cpn@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 280 201",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-cpn@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 280 202",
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
def promotion_a(tenant_a, category_a):
    now = timezone.now()
    with tenant_context(tenant_a.id):
        promo = Promotion.objects.create(
            tenant_id=tenant_a.id,
            name={"fr": "Promo support"},
            discount_type="percentage",
            discount_value=Decimal("10.000"),
            min_order_amount=Decimal("0.000"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            is_active=True,
        )
        promo.applicable_categories.set([category_a])
        return promo


@pytest.fixture
def promotion_b(tenant_b, category_b):
    now = timezone.now()
    with tenant_context(tenant_b.id):
        promo = Promotion.objects.create(
            tenant_id=tenant_b.id,
            name={"fr": "Promo B support"},
            discount_type="percentage",
            discount_value=Decimal("10.000"),
            min_order_amount=Decimal("0.000"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=30),
            is_active=True,
        )
        promo.applicable_categories.set([category_b])
        return promo


@pytest.fixture
def active_coupon_a(tenant_a):
    now = timezone.now()
    with tenant_context(tenant_a.id):
        return Coupon.objects.create(
            tenant_id=tenant_a.id,
            code="SAVE10",
            discount_type="percentage",
            discount_value=Decimal("10.000"),
            min_order_amount=Decimal("0.000"),
            max_uses_per_customer=1,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=1),
            is_active=True,
        )


@pytest.fixture
def inactive_coupon_a(tenant_a):
    now = timezone.now()
    with tenant_context(tenant_a.id):
        return Coupon.objects.create(
            tenant_id=tenant_a.id,
            code="INACTIVE20",
            discount_type="fixed_amount",
            discount_value=Decimal("2.000"),
            min_order_amount=Decimal("20.000"),
            max_uses_per_customer=1,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=1),
            is_active=False,
        )


@pytest.fixture
def expired_coupon_a(tenant_a):
    now = timezone.now()
    with tenant_context(tenant_a.id):
        return Coupon.objects.create(
            tenant_id=tenant_a.id,
            code="EXPIRED5",
            discount_type="percentage",
            discount_value=Decimal("5.000"),
            min_order_amount=Decimal("0.000"),
            max_uses_per_customer=1,
            starts_at=now - timedelta(days=10),
            ends_at=now - timedelta(days=5),
            is_active=True,
        )


@pytest.fixture
def exhausted_coupon_a(tenant_a):
    now = timezone.now()
    with tenant_context(tenant_a.id):
        return Coupon.objects.create(
            tenant_id=tenant_a.id,
            code="EXHAUSTED10",
            discount_type="percentage",
            discount_value=Decimal("10.000"),
            min_order_amount=Decimal("0.000"),
            max_uses=5,
            used_count=5,
            max_uses_per_customer=1,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=1),
            is_active=True,
        )


@pytest.fixture
def coupon_b(tenant_b):
    now = timezone.now()
    with tenant_context(tenant_b.id):
        return Coupon.objects.create(
            tenant_id=tenant_b.id,
            code="SAVE10",
            discount_type="percentage",
            discount_value=Decimal("10.000"),
            min_order_amount=Decimal("0.000"),
            max_uses_per_customer=1,
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=1),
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


def _future_window():
    now = timezone.now()
    return (
        (now + timedelta(days=1)).isoformat(),
        (now + timedelta(days=30)).isoformat(),
    )


# ---------------------------------------------------------------------------
# Tests — Lecture
# ---------------------------------------------------------------------------
class TestCouponReadAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, active_coupon_a, coupon_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{COUPONS_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [c["id"] for c in resp.data["results"]]
        assert str(active_coupon_a.id) in ids
        assert str(coupon_b.id) not in ids

    def test_cannot_retrieve_other_tenant_coupon(
        self, client, owner_a, tenant_a, coupon_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{COUPONS_BASE}/{coupon_b.pk}/")
        assert resp.status_code == 404

    def test_filter_is_active(
        self, client, owner_a, tenant_a, active_coupon_a, inactive_coupon_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{COUPONS_BASE}/?is_active=false")
        assert resp.status_code == 200, resp.content
        ids = [c["id"] for c in resp.data["results"]]
        assert str(inactive_coupon_a.id) in ids
        assert str(active_coupon_a.id) not in ids

    def test_filter_discount_type(
        self, client, owner_a, tenant_a, active_coupon_a, inactive_coupon_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{COUPONS_BASE}/?discount_type=fixed_amount")
        assert resp.status_code == 200, resp.content
        ids = [c["id"] for c in resp.data["results"]]
        assert str(inactive_coupon_a.id) in ids
        assert str(active_coupon_a.id) not in ids

    def test_is_currently_active_and_exhausted_flags(
        self, client, owner_a, tenant_a,
        active_coupon_a, inactive_coupon_a,
        expired_coupon_a, exhausted_coupon_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{COUPONS_BASE}/")
        assert resp.status_code == 200, resp.content
        by_id = {c["id"]: c for c in resp.data["results"]}

        assert by_id[str(active_coupon_a.id)]["is_currently_active"] is True
        assert by_id[str(active_coupon_a.id)]["is_exhausted"] is False

        assert by_id[str(inactive_coupon_a.id)]["is_currently_active"] is False
        assert by_id[str(inactive_coupon_a.id)]["is_exhausted"] is False

        assert by_id[str(expired_coupon_a.id)]["is_currently_active"] is False

        assert by_id[str(exhausted_coupon_a.id)]["is_currently_active"] is True
        assert by_id[str(exhausted_coupon_a.id)]["is_exhausted"] is True

    def test_currently_active_action(
        self, client, owner_a, tenant_a,
        active_coupon_a, inactive_coupon_a,
        expired_coupon_a, exhausted_coupon_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{COUPONS_BASE}/currently-active/")
        assert resp.status_code == 200, resp.content
        ids = [c["id"] for c in resp.data["results"]]
        assert str(active_coupon_a.id) in ids
        # `exhausted` est actif ET dans la fenêtre → retourné (is_exhausted=True)
        assert str(exhausted_coupon_a.id) in ids
        assert str(inactive_coupon_a.id) not in ids
        assert str(expired_coupon_a.id) not in ids


# ---------------------------------------------------------------------------
# Tests — Création
# ---------------------------------------------------------------------------
class TestCouponCreateAPI:

    def test_create_percentage_coupon(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": "SAVE15",
                "discount_type": "percentage",
                "discount_value": "15.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
                "is_active": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["code"] == "SAVE15"
        assert resp.data["used_count"] == 0

    def test_create_fixed_amount_coupon(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": "FIXED2",
                "discount_type": "fixed_amount",
                "discount_value": "2.000",
                "min_order_amount": "20.000",
                "starts_at": starts,
                "ends_at": ends,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["discount_type"] == "fixed_amount"

    def test_create_code_is_uppercased(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": "save15",
                "discount_type": "percentage",
                "discount_value": "15.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["code"] == "SAVE15"

    def test_create_with_promotion(
        self, client, owner_a, tenant_a, promotion_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": "LINKED10",
                "promotion": str(promotion_a.pk),
                "discount_type": "percentage",
                "discount_value": "10.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["promotion"] == str(promotion_a.pk)

    def test_create_with_cross_tenant_promotion_fails(
        self, client, owner_a, tenant_a, promotion_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": "CROSS10",
                "promotion": str(promotion_b.pk),
                "discount_type": "percentage",
                "discount_value": "10.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_ends_before_starts_fails(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": "BADDATES",
                "discount_type": "percentage",
                "discount_value": "10.000",
                "min_order_amount": "0.000",
                "starts_at": ends,
                "ends_at": starts,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_percentage_gt_100_fails(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": "OVER100",
                "discount_type": "percentage",
                "discount_value": "150.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_fixed_amount_gt_min_order_fails(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": "FIXEDHIGH",
                "discount_type": "fixed_amount",
                "discount_value": "50.000",
                "min_order_amount": "30.000",
                "starts_at": starts,
                "ends_at": ends,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_max_discount_on_fixed_fails(
        self, client, owner_a, tenant_a
    ):
        """max_discount_amount n'a de sens que pour un pourcentage."""
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": "MAXONFIXED",
                "discount_type": "fixed_amount",
                "discount_value": "2.000",
                "min_order_amount": "20.000",
                "max_discount_amount": "5.000",
                "starts_at": starts,
                "ends_at": ends,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_duplicate_code_fails(
        self, client, owner_a, tenant_a, active_coupon_a
    ):
        """Unicité (tenant, code) → 400."""
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": active_coupon_a.code,
                "discount_type": "percentage",
                "discount_value": "15.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
            },
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests — Update / Delete
# ---------------------------------------------------------------------------
class TestCouponUpdateDeleteAPI:

    def test_update_is_active(
        self, client, owner_a, tenant_a, active_coupon_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{COUPONS_BASE}/{active_coupon_a.pk}/",
            {"is_active": False},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        active_coupon_a.refresh_from_db()
        assert active_coupon_a.is_active is False

    def test_cannot_update_other_tenant_coupon(
        self, client, owner_a, tenant_a, coupon_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{COUPONS_BASE}/{coupon_b.pk}/",
            {"is_active": False},
            format="json",
        )
        assert resp.status_code == 404

    def test_delete_coupon(
        self, client, owner_a, tenant_a, active_coupon_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"{COUPONS_BASE}/{active_coupon_a.pk}/")
        assert resp.status_code == 204, resp.content
        assert not Coupon.unscoped_objects.filter(
            pk=active_coupon_a.pk
        ).exists()


# ---------------------------------------------------------------------------
# Tests — Permissions
# ---------------------------------------------------------------------------
class TestCouponPermissions:

    def test_cashier_can_view_coupons(
        self, client, cashier_a, tenant_a, active_coupon_a
    ):
        """
        Un caissier DOIT pouvoir consulter les coupons (application en caisse).

        Seule la gestion (create/update/delete) exige `coupons.manage`,
        réservée à BUSINESS_OWNER / MANAGER.
        """
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{COUPONS_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [c["id"] for c in resp.data["results"]]
        assert str(active_coupon_a.id) in ids

    def test_cashier_cannot_create_coupon(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{COUPONS_BASE}/",
            {
                "code": "HACK10",
                "discount_type": "percentage",
                "discount_value": "10.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{COUPONS_BASE}/")
        assert resp.status_code == 401