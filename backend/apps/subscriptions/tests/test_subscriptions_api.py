"""Tests API subscriptions — plans + abonnements."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.permissions.models import Role, UserRole
from apps.subscriptions.models import Plan, Subscription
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
        phone="+216 22 700 700",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 700 700",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def plan_starter():
    return Plan.objects.create(
        code="starter",
        name={"fr": "Starter"},
        monthly_price=Decimal("29.000"),
        yearly_price=Decimal("290.000"),
        trial_days=14,
        max_branches=1,
        max_users=5,
        max_products=100,
    )


@pytest.fixture
def platform_admin():
    return User.objects.create_user(
        email="super-sub@x.tn",
        password="secret123",
        first_name="Super",
        last_name="Admin",
        phone="+216 99 700 001",
        is_platform_admin=True,
        is_staff=True,
        is_superuser=True,
    )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-sub@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="Sub",
        phone="+216 99 700 002",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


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
# Plans
# ---------------------------------------------------------------------------
class TestPlanAPI:

    def test_any_authenticated_lists_plans(
        self, client, owner_a, tenant_a, plan_starter
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/saas/plans/")
        assert resp.status_code == 200, resp.content
        codes = [p["code"] for p in resp.data["results"]]
        assert "starter" in codes

    def test_platform_admin_creates_plan(self, client, platform_admin):
        _auth(client, platform_admin, "tenant-a")  # header factice
        resp = client.post(
            "/api/v1/saas/plans/",
            {
                "code": "pro",
                "name": {"fr": "Pro"},
                "monthly_price": "99.000",
                "yearly_price": "990.000",
                "trial_days": 14,
                "max_branches": 5,
                "max_users": 20,
                "max_products": 500,
                "features": {"pos": True, "loyalty": True},
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert Plan.objects.filter(code="pro").exists()

    def test_owner_cannot_create_plan(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/saas/plans/",
            {
                "code": "hack",
                "name": {"fr": "Hack"},
                "monthly_price": "0.000",
                "yearly_price": "0.000",
            },
            format="json",
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Subscriptions
# ---------------------------------------------------------------------------
class TestSubscriptionAPI:

    def test_owner_creates_subscription_for_own_tenant(
        self, client, owner_a, tenant_a, plan_starter
    ):
        _auth(client, owner_a, tenant_a.slug)
        now = timezone.now()
        resp = client.post(
            "/api/v1/saas/subscriptions/",
            {
                "plan": str(plan_starter.pk),
                "billing_cycle": "monthly",
                "status": "trialing",
                "starts_at": now.isoformat(),
                "ends_at": (now + timedelta(days=14)).isoformat(),
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        sub = Subscription.objects.get(tenant=tenant_a)
        # Prix auto-calculé depuis le plan
        assert sub.price_at_subscription == plan_starter.monthly_price

    def test_price_is_auto_computed_from_yearly(
        self, client, owner_a, tenant_a, plan_starter
    ):
        _auth(client, owner_a, tenant_a.slug)
        now = timezone.now()
        resp = client.post(
            "/api/v1/saas/subscriptions/",
            {
                "plan": str(plan_starter.pk),
                "billing_cycle": "yearly",
                "status": "active",
                "starts_at": now.isoformat(),
                "ends_at": (now + timedelta(days=365)).isoformat(),
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        sub = Subscription.objects.get(tenant=tenant_a)
        assert sub.price_at_subscription == plan_starter.yearly_price

    def test_list_subscriptions_scoped_to_tenant(
        self, client, owner_a, tenant_a, tenant_b, plan_starter
    ):
        # Crée une sub pour A et une pour B
        now = timezone.now()
        Subscription.objects.create(
            tenant=tenant_a, plan=plan_starter, status="active",
            price_at_subscription=plan_starter.monthly_price,
            starts_at=now, ends_at=now + timedelta(days=30),
        )
        Subscription.objects.create(
            tenant=tenant_b, plan=plan_starter, status="active",
            price_at_subscription=plan_starter.monthly_price,
            starts_at=now, ends_at=now + timedelta(days=30),
        )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/saas/subscriptions/")
        assert resp.status_code == 200, resp.content
        assert len(resp.data["results"]) == 1
        assert resp.data["results"][0]["tenant_slug"] == "tenant-a"

    def test_cannot_create_two_active_subscriptions_same_tenant(
        self, client, owner_a, tenant_a, plan_starter
    ):
        """La contrainte unique_active_subscription_per_tenant doit rejeter."""
        now = timezone.now()
        Subscription.objects.create(
            tenant=tenant_a, plan=plan_starter, status="active",
            price_at_subscription=plan_starter.monthly_price,
            starts_at=now, ends_at=now + timedelta(days=30),
        )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/saas/subscriptions/",
            {
                "plan": str(plan_starter.pk),
                "billing_cycle": "monthly",
                "status": "active",
                "starts_at": now.isoformat(),
                "ends_at": (now + timedelta(days=30)).isoformat(),
            },
            format="json",
        )
        # 400 (ValidationError) ou 409 (IntegrityError)
        assert resp.status_code in (400, 409), resp.content

    def test_cancel_subscription(
        self, client, owner_a, tenant_a, plan_starter
    ):
        now = timezone.now()
        sub = Subscription.objects.create(
            tenant=tenant_a, plan=plan_starter, status="active",
            price_at_subscription=plan_starter.monthly_price,
            starts_at=now, ends_at=now + timedelta(days=30),
        )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"/api/v1/saas/subscriptions/{sub.pk}/cancel/")
        assert resp.status_code == 200, resp.content
        sub.refresh_from_db()
        assert sub.status == Subscription.Status.CANCELLED
        assert sub.cancelled_at is not None

    def test_cannot_cancel_already_cancelled(
        self, client, owner_a, tenant_a, plan_starter
    ):
        now = timezone.now()
        sub = Subscription.objects.create(
            tenant=tenant_a, plan=plan_starter, status="cancelled",
            price_at_subscription=plan_starter.monthly_price,
            starts_at=now, ends_at=now + timedelta(days=30),
            cancelled_at=now,
        )
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"/api/v1/saas/subscriptions/{sub.pk}/cancel/")
        assert resp.status_code == 400

    def test_owner_cannot_create_without_tenant_context(
        self, client, owner_a
    ):
        """Sans header X-Tenant-Slug → 400 (tenant absent)."""
        _auth(client, owner_a)  # pas de tenant_slug
        resp = client.post(
            "/api/v1/saas/subscriptions/",
            {
                "plan": "00000000-0000-0000-0000-000000000000",
                "billing_cycle": "monthly",
                "status": "trialing",
                "starts_at": timezone.now().isoformat(),
                "ends_at": (timezone.now() + timedelta(days=14)).isoformat(),
            },
            format="json",
        )
        assert resp.status_code in (400, 403)

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/saas/subscriptions/")
        assert resp.status_code == 401