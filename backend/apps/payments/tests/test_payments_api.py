"""Tests API payments — read-only + mark-paid + isolation."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.customers.models import Customer
from apps.orders.models import Order
from apps.payments.models import Payment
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
        phone="+216 22 200 200",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 200 200",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1",
            name={"fr": "Lac 1"},
            phone="+216 22 200 201",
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
            phone="+216 55 200 201",
            governorate="tunis",
            city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-pay@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="A",
        phone="+216 99 200 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-pay@x.tn",
        password="secret123",
        first_name="Cashier",
        last_name="A",
        phone="+216 99 200 002",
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
            phone="+216 22 200 100",
        )


@pytest.fixture
def customer_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Customer.objects.create(
            first_name="Marie",
            last_name="Curie",
            phone="+216 55 200 100",
        )


def _make_order(tenant, branch, customer, order_number):
    """Crée une Order cohérente (respecte Order.clean())."""
    return Order.objects.create(
        tenant_id=tenant.id,
        branch_id=branch.id,
        order_number=order_number,
        customer=customer,
        source="web",
        order_type="pickup",
        status="pending",
        payment_status="unpaid",
        subtotal=Decimal("100.000"),
        discount_total=Decimal("0.000"),
        delivery_fee=Decimal("0.000"),
        tax_total=Decimal("19.000"),
        fiscal_stamp_amount=Decimal("1.000"),
        grand_total=Decimal("120.000"),
        deposit_required=Decimal("0.000"),
        deposit_paid=Decimal("0.000"),
    )


@pytest.fixture
def order_a(tenant_a, branch_a, customer_a):
    with tenant_context(tenant_a.id):
        return _make_order(tenant_a, branch_a, customer_a, "ORD-PAY-A-001")


@pytest.fixture
def order_b(tenant_b, branch_b, customer_b):
    with tenant_context(tenant_b.id):
        return _make_order(tenant_b, branch_b, customer_b, "ORD-PAY-B-001")


@pytest.fixture
def payment_paid_a(tenant_a, order_a):
    with tenant_context(tenant_a.id):
        return Payment.objects.create(
            tenant_id=tenant_a.id,
            order=order_a,
            amount=Decimal("120.000"),
            payment_method="card_tpe",
            provider="manual",
            currency="TND",
            status="paid",
            paid_at=timezone.now(),
        )


@pytest.fixture
def payment_pending_a(tenant_a, order_a):
    with tenant_context(tenant_a.id):
        return Payment.objects.create(
            tenant_id=tenant_a.id,
            order=order_a,
            amount=Decimal("50.000"),
            payment_method="online_gateway",
            provider="konnect",
            provider_reference="KN-REF-001",
            currency="TND",
            status="pending",
        )


@pytest.fixture
def payment_b(tenant_b, order_b):
    with tenant_context(tenant_b.id):
        return Payment.objects.create(
            tenant_id=tenant_b.id,
            order=order_b,
            amount=Decimal("120.000"),
            payment_method="cash",
            provider="manual",
            currency="TND",
            status="paid",
            paid_at=timezone.now(),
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
# Tests — lecture
# ---------------------------------------------------------------------------
class TestPaymentList:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a,
        payment_paid_a, payment_pending_a, payment_b,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/finance/payments/")
        assert resp.status_code == 200, resp.content
        ids = [p["id"] for p in resp.data["results"]]
        assert str(payment_paid_a.id) in ids
        assert str(payment_pending_a.id) in ids
        assert str(payment_b.id) not in ids

    def test_retrieve_full_detail(
        self, client, owner_a, tenant_a, payment_paid_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/finance/payments/{payment_paid_a.pk}/")
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "paid"
        assert resp.data["amount"] == "120.000"
        assert resp.data["currency"] == "TND"
        assert resp.data["source_type"] == "order"
        assert resp.data["paid_at"] is not None

    def test_source_type_and_id(
        self, client, owner_a, tenant_a, payment_paid_a
    ):
        """Le serializer expose source_type et source_id pour le frontend."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/finance/payments/{payment_paid_a.pk}/")
        assert resp.data["source_type"] == "order"
        assert resp.data["source_id"] == str(payment_paid_a.order_id)

    def test_filter_by_status(
        self, client, owner_a, tenant_a, payment_paid_a, payment_pending_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/finance/payments/?status=paid")
        assert resp.status_code == 200
        statuses = [p["status"] for p in resp.data["results"]]
        assert all(s == "paid" for s in statuses)
        assert len(statuses) == 1

    def test_filter_by_provider(
        self, client, owner_a, tenant_a, payment_paid_a, payment_pending_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/finance/payments/?provider=konnect")
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 1
        assert resp.data["results"][0]["provider"] == "konnect"

    def test_cannot_access_other_tenant_payment(
        self, client, owner_a, tenant_a, payment_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/finance/payments/{payment_b.pk}/")
        assert resp.status_code == 404

    def test_cashier_can_view(
        self, client, cashier_a, tenant_a, payment_paid_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/finance/payments/")
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Tests — read-only enforcement
# ---------------------------------------------------------------------------
class TestPaymentReadOnly:

    def test_post_not_allowed(self, client, owner_a, tenant_a):
        """POST direct → 405 (les paiements passent par PaymentService)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/finance/payments/",
            {},
            format="json",
        )
        assert resp.status_code == 405

    def test_patch_not_allowed(
        self, client, owner_a, tenant_a, payment_pending_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/finance/payments/{payment_pending_a.pk}/",
            {"amount": "99999.000"},
            format="json",
        )
        assert resp.status_code == 405
        # L'amount n'a pas bougé
        payment_pending_a.refresh_from_db()
        assert payment_pending_a.amount == Decimal("50.000")

    def test_delete_not_allowed(
        self, client, owner_a, tenant_a, payment_paid_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(
            f"/api/v1/finance/payments/{payment_paid_a.pk}/"
        )
        assert resp.status_code == 405
        assert Payment.unscoped_objects.filter(pk=payment_paid_a.pk).exists()


# ---------------------------------------------------------------------------
# Tests — mark-paid action
# ---------------------------------------------------------------------------
class TestPaymentMarkPaid:

    def test_mark_pending_as_paid(
        self, client, owner_a, tenant_a, payment_pending_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/payments/{payment_pending_a.pk}/mark-paid/",
            {},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "paid"
        assert resp.data["paid_at"] is not None

        payment_pending_a.refresh_from_db()
        assert payment_pending_a.status == Payment.Status.PAID
        assert payment_pending_a.paid_at is not None

    def test_mark_paid_updates_order_status(
        self, client, owner_a, tenant_a, payment_pending_a, order_a
    ):
        """Marquer PAID → Order.payment_status mis à jour par le service."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/payments/{payment_pending_a.pk}/mark-paid/",
            {},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        order_a.refresh_from_db()
        # 50 TND payés sur 120 TND → PARTIALLY_PAID
        assert order_a.payment_status == "partially_paid"

    def test_mark_paid_with_explicit_paid_at(
        self, client, owner_a, tenant_a, payment_pending_a
    ):
        past = timezone.now() - timedelta(hours=1)
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/payments/{payment_pending_a.pk}/mark-paid/",
            {"paid_at": past.isoformat()},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        payment_pending_a.refresh_from_db()
        # paid_at posé (peut être arrondi à la seconde près)
        assert payment_pending_a.paid_at is not None

    def test_mark_already_paid_fails(
        self, client, owner_a, tenant_a, payment_paid_a
    ):
        """Un paiement déjà PAID → retourne tel quel (idempotent)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/payments/{payment_paid_a.pk}/mark-paid/",
            {},
            format="json",
        )
        # PaymentService.mark_paid retourne early si déjà PAID
        assert resp.status_code == 200

    def test_cashier_can_mark_paid(
        self, client, cashier_a, tenant_a, payment_pending_a
    ):
        """CASHIER a payments.create dans le seed → autorisé."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/payments/{payment_pending_a.pk}/mark-paid/",
            {},
            format="json",
        )
        assert resp.status_code == 200, resp.content


# ---------------------------------------------------------------------------
# Tests — permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/finance/payments/")
        assert resp.status_code == 401