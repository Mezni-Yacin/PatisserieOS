"""Tests API analytics — DailyBranchMetric (read-only + summary)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.analytics.models import DailyBranchMetric
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

ANALYTICS_BASE = "/api/v1/analytics/daily-branch-metrics"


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
def branch_a2(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 22 280 282",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="BIZ-1", name={"fr": "Bizerte"},
            phone="+216 55 280 281",
            governorate="bizerte", city="Bizerte",
            address_line="Rue de la Plage",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-ana@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 280 701",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def pastry_chef_a(tenant_a, branch_a):
    """Rôle PASTRY_CHEF : n'a PAS analytics.view → 403 attendu."""
    u = User.objects.create_user(
        email="chef-ana@x.tn", password="secret123",
        first_name="Chef", last_name="A",
        phone="+216 99 280 702",
    )
    role = Role.objects.get(code="PASTRY_CHEF", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    """Rôle CASHIER : n'a PAS analytics.view → 403 attendu."""
    u = User.objects.create_user(
        email="cashier-ana@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 280 703",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


def _make_metric(tenant, branch, day, **overrides):
    """Helper : crée un DailyBranchMetric cohérent (net_revenue, avg_basket)."""
    orders = overrides.get("orders_count", 10)
    pos = overrides.get("pos_sales_count", 5)
    gross = overrides.get("gross_revenue", Decimal("1000.000"))
    refunds = overrides.get("refunds_total", Decimal("50.000"))
    discounts = overrides.get("discounts_total", Decimal("100.000"))
    new_customers = overrides.get("new_customers_count", 3)

    net = gross - refunds
    total_tx = orders + pos
    avg = (
        (gross / total_tx).quantize(Decimal("0.001"))
        if total_tx > 0
        else Decimal("0.000")
    )

    with tenant_context(tenant.id):
        return DailyBranchMetric.objects.create(
            tenant_id=tenant.id,
            branch_id=branch.id,
            date=day,
            orders_count=orders,
            pos_sales_count=pos,
            gross_revenue=gross,
            net_revenue=net,
            discounts_total=discounts,
            refunds_total=refunds,
            average_basket=avg,
            new_customers_count=new_customers,
        )


@pytest.fixture
def metric_a_d1(tenant_a, branch_a):
    return _make_metric(
        tenant_a, branch_a, date.today() - timedelta(days=1),
        orders_count=10, pos_sales_count=5,
        gross_revenue=Decimal("1000.000"),
        refunds_total=Decimal("50.000"),
        discounts_total=Decimal("100.000"),
        new_customers_count=3,
    )


@pytest.fixture
def metric_a_d2(tenant_a, branch_a):
    return _make_metric(
        tenant_a, branch_a, date.today() - timedelta(days=2),
        orders_count=8, pos_sales_count=4,
        gross_revenue=Decimal("800.000"),
        refunds_total=Decimal("0.000"),
        discounts_total=Decimal("0.000"),
        new_customers_count=2,
    )


@pytest.fixture
def metric_a2_d1(tenant_a, branch_a2):
    return _make_metric(
        tenant_a, branch_a2, date.today() - timedelta(days=1),
        orders_count=20, pos_sales_count=10,
        gross_revenue=Decimal("2000.000"),
        refunds_total=Decimal("100.000"),
        discounts_total=Decimal("200.000"),
        new_customers_count=5,
    )


@pytest.fixture
def metric_b_d1(tenant_b, branch_b):
    return _make_metric(
        tenant_b, branch_b, date.today() - timedelta(days=1),
        orders_count=30, pos_sales_count=20,
        gross_revenue=Decimal("3000.000"),
        refunds_total=Decimal("150.000"),
        discounts_total=Decimal("300.000"),
        new_customers_count=8,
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
class TestDailyBranchMetricReadAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, metric_a_d1, metric_b_d1
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{ANALYTICS_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [m["id"] for m in resp.data["results"]]
        assert str(metric_a_d1.id) in ids
        assert str(metric_b_d1.id) not in ids

    def test_cannot_retrieve_other_tenant_metric(
        self, client, owner_a, tenant_a, metric_b_d1
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{ANALYTICS_BASE}/{metric_b_d1.pk}/")
        assert resp.status_code == 404

    def test_filter_by_branch(
        self, client, owner_a, tenant_a,
        metric_a_d1, metric_a2_d1, branch_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{ANALYTICS_BASE}/?branch={branch_a.pk}")
        assert resp.status_code == 200, resp.content
        ids = [m["id"] for m in resp.data["results"]]
        assert str(metric_a_d1.id) in ids
        assert str(metric_a2_d1.id) not in ids

    def test_filter_by_exact_date(
        self, client, owner_a, tenant_a, metric_a_d1, metric_a_d2
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"{ANALYTICS_BASE}/?date={metric_a_d1.date.isoformat()}"
        )
        assert resp.status_code == 200, resp.content
        ids = [m["id"] for m in resp.data["results"]]
        assert str(metric_a_d1.id) in ids
        assert str(metric_a_d2.id) not in ids

    def test_filter_by_date_range(
        self, client, owner_a, tenant_a, metric_a_d1, metric_a_d2
    ):
        _auth(client, owner_a, tenant_a.slug)
        date_from = metric_a_d2.date.isoformat()
        date_to = metric_a_d1.date.isoformat()
        resp = client.get(
            f"{ANALYTICS_BASE}/?date_from={date_from}&date_to={date_to}"
        )
        assert resp.status_code == 200, resp.content
        ids = [m["id"] for m in resp.data["results"]]
        assert str(metric_a_d1.id) in ids
        assert str(metric_a_d2.id) in ids

    def test_date_range_outside_returns_empty(
        self, client, owner_a, tenant_a, metric_a_d1
    ):
        _auth(client, owner_a, tenant_a.slug)
        future = (date.today() + timedelta(days=30)).isoformat()
        resp = client.get(f"{ANALYTICS_BASE}/?date_from={future}")
        assert resp.status_code == 200, resp.content
        assert resp.data["results"] == []


# ---------------------------------------------------------------------------
# Tests — ReadOnly (aucune écriture autorisée)
# ---------------------------------------------------------------------------
class TestDailyBranchMetricReadOnlyAPI:

    def test_post_not_allowed(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{ANALYTICS_BASE}/",
            {
                "date": date.today().isoformat(),
                "orders_count": 1,
                "gross_revenue": "100.000",
                "net_revenue": "100.000",
                "average_basket": "100.000",
            },
            format="json",
        )
        assert resp.status_code == 405, resp.content

    def test_patch_not_allowed(
        self, client, owner_a, tenant_a, metric_a_d1
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{ANALYTICS_BASE}/{metric_a_d1.pk}/",
            {"orders_count": 999},
            format="json",
        )
        assert resp.status_code == 405, resp.content

    def test_delete_not_allowed(
        self, client, owner_a, tenant_a, metric_a_d1
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"{ANALYTICS_BASE}/{metric_a_d1.pk}/")
        assert resp.status_code == 405, resp.content


# ---------------------------------------------------------------------------
# Tests — Action summary
# ---------------------------------------------------------------------------
class TestDailyBranchMetricSummaryAPI:

    def test_summary_totals(
        self, client, owner_a, tenant_a, metric_a_d1, metric_a_d2
    ):
        """
        Vérifie l'agrégat :
          - orders_count = 10 + 8 = 18
          - pos_sales_count = 5 + 4 = 9
          - gross_revenue = 1000 + 800 = 1800
          - net_revenue = 950 + 800 = 1750
          - total_transactions = 27
          - average_basket recalculé = 1800 / 27 = 66.667
        """
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{ANALYTICS_BASE}/summary/")
        assert resp.status_code == 200, resp.content

        totals = resp.data["totals"]
        assert totals["orders_count"] == 18
        assert totals["pos_sales_count"] == 9
        assert totals["total_transactions"] == 27
        assert totals["gross_revenue"] == "1800.000"
        assert totals["net_revenue"] == "1750.000"
        # ⚠️ Le panier moyen est recalculé (1800 / 27), pas moyenné.
        assert totals["average_basket"] == "66.667"

    def test_summary_with_branch_filter(
        self, client, owner_a, tenant_a,
        metric_a_d1, metric_a_d2, metric_a2_d1, branch_a,
    ):
        """Avec `?branch=branch_a`, seuls les metrics de cette branche comptent."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"{ANALYTICS_BASE}/summary/?branch={branch_a.pk}"
        )
        assert resp.status_code == 200, resp.content
        totals = resp.data["totals"]
        assert totals["orders_count"] == 18
        assert totals["gross_revenue"] == "1800.000"
        # La branche a2 contribue 2000 mais on l'a filtrée.
        assert totals["pos_sales_count"] == 9

    def test_summary_with_date_range(
        self, client, owner_a, tenant_a, metric_a_d1, metric_a_d2
    ):
        """Avec `?date_from`, on exclut les metrics hors plage."""
        _auth(client, owner_a, tenant_a.slug)
        date_from = metric_a_d1.date.isoformat()
        resp = client.get(f"{ANALYTICS_BASE}/summary/?date_from={date_from}")
        assert resp.status_code == 200, resp.content
        totals = resp.data["totals"]
        # Seule metric_a_d1 (date = date_from) est comptée
        assert totals["orders_count"] == 10
        assert totals["gross_revenue"] == "1000.000"

    def test_summary_empty_returns_zeros(
        self, client, owner_a, tenant_a
    ):
        """Aucune métrique → totals à 0, average_basket = 0.000."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{ANALYTICS_BASE}/summary/")
        assert resp.status_code == 200, resp.content
        assert resp.data["count"] == 0
        totals = resp.data["totals"]
        assert totals["orders_count"] == 0
        assert totals["gross_revenue"] == "0.000"
        assert totals["average_basket"] == "0.000"

    def test_summary_lists_branches(
        self, client, owner_a, tenant_a,
        metric_a_d1, metric_a2_d1, branch_a, branch_a2,
    ):
        """`branches` liste les IDs concernés (dédupliqués)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{ANALYTICS_BASE}/summary/")
        assert resp.status_code == 200, resp.content
        branches = set(resp.data["branches"])
        assert str(branch_a.pk) in branches
        assert str(branch_a2.pk) in branches


# ---------------------------------------------------------------------------
# Tests — Permissions
# ---------------------------------------------------------------------------
class TestDailyBranchMetricPermissions:

    def test_pastry_chef_cannot_view(
        self, client, pastry_chef_a, tenant_a, metric_a_d1
    ):
        """PASTRY_CHEF n'a pas `analytics.view` → 403."""
        _auth(client, pastry_chef_a, tenant_a.slug)
        resp = client.get(f"{ANALYTICS_BASE}/")
        assert resp.status_code == 403

    def test_pastry_chef_cannot_view_summary(
        self, client, pastry_chef_a, tenant_a, metric_a_d1
    ):
        _auth(client, pastry_chef_a, tenant_a.slug)
        resp = client.get(f"{ANALYTICS_BASE}/summary/")
        assert resp.status_code == 403

    def test_cashier_cannot_view(
        self, client, cashier_a, tenant_a, metric_a_d1
    ):
        """CASHIER n'a pas `analytics.view` → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{ANALYTICS_BASE}/")
        assert resp.status_code == 403

    def test_cashier_cannot_view_summary(
        self, client, cashier_a, tenant_a, metric_a_d1
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{ANALYTICS_BASE}/summary/")
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{ANALYTICS_BASE}/")
        assert resp.status_code == 401