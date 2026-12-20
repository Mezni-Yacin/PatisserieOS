"""Tests API promotions — CRUD + validation + permissions."""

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
from apps.products.models import Product
from apps.promotions.models import Promotion
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

# FIX: préfixe réel — apps/api/urls.py monte apps.promotions.urls sous
# `marketing/`, pas `ops/`. Toutes les URLs des tests utilisent cette base.
PROMOS_BASE = "/api/v1/marketing/promotions"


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
        email="owner-promo@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 280 101",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-promo@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 280 102",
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
def category_a2(tenant_a):
    with tenant_context(tenant_a.id):
        return Category.objects.create(
            name={"fr": "Pâtisseries"}, slug="patisseries",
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
def active_promotion_a(tenant_a, category_a):
    now = timezone.now()
    with tenant_context(tenant_a.id):
        promo = Promotion.objects.create(
            tenant_id=tenant_a.id,
            name={"fr": "Promo active"},
            description={"fr": "10% sur les gâteaux"},
            discount_type="percentage",
            discount_value=Decimal("10.000"),
            min_order_amount=Decimal("0.000"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=1),
            is_active=True,
        )
        promo.applicable_categories.set([category_a])
        return promo


@pytest.fixture
def inactive_promotion_a(tenant_a, product_a):
    now = timezone.now()
    with tenant_context(tenant_a.id):
        promo = Promotion.objects.create(
            tenant_id=tenant_a.id,
            name={"fr": "Promo inactive"},
            discount_type="fixed_amount",
            discount_value=Decimal("2.000"),
            min_order_amount=Decimal("20.000"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=1),
            is_active=False,
        )
        promo.applicable_products.set([product_a])
        return promo


@pytest.fixture
def expired_promotion_a(tenant_a, category_a):
    now = timezone.now()
    with tenant_context(tenant_a.id):
        promo = Promotion.objects.create(
            tenant_id=tenant_a.id,
            name={"fr": "Promo expirée"},
            discount_type="percentage",
            discount_value=Decimal("5.000"),
            min_order_amount=Decimal("0.000"),
            starts_at=now - timedelta(days=10),
            ends_at=now - timedelta(days=5),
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
            name={"fr": "Promo B"},
            discount_type="percentage",
            discount_value=Decimal("10.000"),
            min_order_amount=Decimal("0.000"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=1),
            is_active=True,
        )
        promo.applicable_categories.set([category_b])
        return promo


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
# Tests — Lecture (list / retrieve)
# ---------------------------------------------------------------------------
class TestPromotionReadAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, active_promotion_a, promotion_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{PROMOS_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [p["id"] for p in resp.data["results"]]
        assert str(active_promotion_a.id) in ids
        assert str(promotion_b.id) not in ids

    def test_cannot_retrieve_other_tenant_promotion(
        self, client, owner_a, tenant_a, promotion_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{PROMOS_BASE}/{promotion_b.pk}/")
        assert resp.status_code == 404

    def test_filter_is_active(
        self, client, owner_a, tenant_a,
        active_promotion_a, inactive_promotion_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{PROMOS_BASE}/?is_active=false")
        assert resp.status_code == 200, resp.content
        ids = [p["id"] for p in resp.data["results"]]
        assert str(inactive_promotion_a.id) in ids
        assert str(active_promotion_a.id) not in ids

    def test_filter_discount_type(
        self, client, owner_a, tenant_a,
        active_promotion_a, inactive_promotion_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{PROMOS_BASE}/?discount_type=fixed_amount")
        assert resp.status_code == 200, resp.content
        ids = [p["id"] for p in resp.data["results"]]
        assert str(inactive_promotion_a.id) in ids
        assert str(active_promotion_a.id) not in ids

    def test_is_currently_active_flag(
        self, client, owner_a, tenant_a,
        active_promotion_a, inactive_promotion_a, expired_promotion_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{PROMOS_BASE}/")
        assert resp.status_code == 200, resp.content
        by_id = {p["id"]: p for p in resp.data["results"]}
        assert by_id[str(active_promotion_a.id)]["is_currently_active"] is True
        assert by_id[str(inactive_promotion_a.id)]["is_currently_active"] is False
        assert by_id[str(expired_promotion_a.id)]["is_currently_active"] is False

    def test_currently_active_action(
        self, client, owner_a, tenant_a,
        active_promotion_a, inactive_promotion_a, expired_promotion_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{PROMOS_BASE}/currently-active/")
        assert resp.status_code == 200, resp.content
        ids = [p["id"] for p in resp.data["results"]]
        assert str(active_promotion_a.id) in ids
        assert str(inactive_promotion_a.id) not in ids
        assert str(expired_promotion_a.id) not in ids


# ---------------------------------------------------------------------------
# Tests — Création
# ---------------------------------------------------------------------------
class TestPromotionCreateAPI:

    def test_create_percentage_promotion(
        self, client, owner_a, tenant_a, category_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{PROMOS_BASE}/",
            {
                "name": {"fr": "Promo -15%"},
                "description": {"fr": "Sur les gâteaux"},
                "discount_type": "percentage",
                "discount_value": "15.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
                "applicable_categories": [str(category_a.pk)],
                "applicable_products": [],
                "is_active": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["discount_type"] == "percentage"
        assert resp.data["applicable_categories"] == [str(category_a.pk)]
        assert Promotion.unscoped_objects.filter(
            pk=resp.data["id"], tenant=tenant_a
        ).exists()

    def test_create_fixed_amount_promotion(
        self, client, owner_a, tenant_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{PROMOS_BASE}/",
            {
                "name": {"fr": "Promo -2 TND"},
                "discount_type": "fixed_amount",
                "discount_value": "2.000",
                "min_order_amount": "20.000",
                "starts_at": starts,
                "ends_at": ends,
                "applicable_products": [str(product_a.pk)],
                "is_active": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["applicable_products"] == [str(product_a.pk)]

    def test_create_without_targets_fails(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{PROMOS_BASE}/",
            {
                "name": {"fr": "Sans cible"},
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
        self, client, owner_a, tenant_a, category_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{PROMOS_BASE}/",
            {
                "name": {"fr": "Dates invalides"},
                "discount_type": "percentage",
                "discount_value": "10.000",
                "min_order_amount": "0.000",
                "starts_at": ends,
                "ends_at": starts,
                "applicable_categories": [str(category_a.pk)],
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_percentage_gt_100_fails(
        self, client, owner_a, tenant_a, category_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{PROMOS_BASE}/",
            {
                "name": {"fr": "Trop de remise"},
                "discount_type": "percentage",
                "discount_value": "150.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
                "applicable_categories": [str(category_a.pk)],
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_fixed_amount_gt_min_order_fails(
        self, client, owner_a, tenant_a, category_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{PROMOS_BASE}/",
            {
                "name": {"fr": "Remise > seuil"},
                "discount_type": "fixed_amount",
                "discount_value": "50.000",
                "min_order_amount": "30.000",
                "starts_at": starts,
                "ends_at": ends,
                "applicable_categories": [str(category_a.pk)],
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_cross_tenant_category_fails(
        self, client, owner_a, tenant_a, category_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{PROMOS_BASE}/",
            {
                "name": {"fr": "Cible autre tenant"},
                "discount_type": "percentage",
                "discount_value": "10.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
                "applicable_categories": [str(category_b.pk)],
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_cross_tenant_product_fails(
        self, client, owner_a, tenant_a, product_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{PROMOS_BASE}/",
            {
                "name": {"fr": "Produit autre tenant"},
                "discount_type": "percentage",
                "discount_value": "10.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
                "applicable_products": [str(product_b.pk)],
            },
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests — Update / Delete
# ---------------------------------------------------------------------------
class TestPromotionUpdateDeleteAPI:

    def test_update_promotion_preserves_targets(
        self, client, owner_a, tenant_a, active_promotion_a, category_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{PROMOS_BASE}/{active_promotion_a.pk}/",
            {"is_active": False},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        active_promotion_a.refresh_from_db()
        assert active_promotion_a.is_active is False

        # FIX: le check M2M doit être fait dans un tenant_context.
        # Sans contexte tenant, `Category.objects` (manager scoped)
        # renvoie un queryset vide et `.exists()` retourne False même
        # si les liens M2M sont bien présents en DB.
        with tenant_context(tenant_a.id):
            assert active_promotion_a.applicable_categories.filter(
                pk=category_a.pk
            ).exists()

    def test_cannot_update_other_tenant_promotion(
        self, client, owner_a, tenant_a, promotion_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{PROMOS_BASE}/{promotion_b.pk}/",
            {"is_active": False},
            format="json",
        )
        assert resp.status_code == 404

    def test_delete_promotion(
        self, client, owner_a, tenant_a, active_promotion_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"{PROMOS_BASE}/{active_promotion_a.pk}/")
        assert resp.status_code == 204, resp.content
        assert not Promotion.unscoped_objects.filter(
            pk=active_promotion_a.pk
        ).exists()


# ---------------------------------------------------------------------------
# Tests — Permissions
# ---------------------------------------------------------------------------
class TestPromotionPermissions:

    def test_cashier_cannot_view_promotions(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{PROMOS_BASE}/")
        assert resp.status_code == 403

    def test_cashier_cannot_create_promotion(
        self, client, cashier_a, tenant_a, category_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        starts, ends = _future_window()
        resp = client.post(
            f"{PROMOS_BASE}/",
            {
                "name": {"fr": "Hack"},
                "discount_type": "percentage",
                "discount_value": "10.000",
                "min_order_amount": "0.000",
                "starts_at": starts,
                "ends_at": ends,
                "applicable_categories": [str(category_a.pk)],
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{PROMOS_BASE}/")
        assert resp.status_code == 401