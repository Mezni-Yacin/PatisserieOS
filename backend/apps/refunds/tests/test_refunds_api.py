"""Tests API refunds — CRUD + workflow + isolation."""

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
from apps.refunds.models import Refund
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
        phone="+216 22 210 210",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 210 210",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 210 211",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 55 210 211",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-ref@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 210 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-ref@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 210 002",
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
            first_name="Jean", last_name="Dupont",
            phone="+216 22 210 100",
        )


@pytest.fixture
def customer_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Customer.objects.create(
            first_name="Marie", last_name="Curie",
            phone="+216 55 210 100",
        )


def _make_order(tenant, branch, customer, order_number):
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
        return _make_order(tenant_a, branch_a, customer_a, "ORD-REF-A-001")


@pytest.fixture
def order_b(tenant_b, branch_b, customer_b):
    with tenant_context(tenant_b.id):
        return _make_order(tenant_b, branch_b, customer_b, "ORD-REF-B-001")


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
def payment_paid_b(tenant_b, order_b):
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
def refund_pending_a(tenant_a, payment_paid_a, order_a):
    with tenant_context(tenant_a.id):
        return Refund.objects.create(
            tenant_id=tenant_a.id,
            payment=payment_paid_a,
            order=order_a,
            amount=Decimal("30.000"),
            reason="Produit non conforme",
            status="pending",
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
class TestRefundList:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a,
        refund_pending_a, tenant_b, payment_paid_b, order_b,
    ):
        with tenant_context(tenant_b.id):
            refund_b = Refund.objects.create(
                tenant_id=tenant_b.id,
                payment=payment_paid_b,
                order=order_b,
                amount=Decimal("10.000"),
                reason="Test",
                status="pending",
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/finance/refunds/")
        assert resp.status_code == 200, resp.content
        ids = [r["id"] for r in resp.data["results"]]
        assert str(refund_pending_a.id) in ids
        assert str(refund_b.id) not in ids

    def test_retrieve_full_detail(
        self, client, owner_a, tenant_a, refund_pending_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"/api/v1/finance/refunds/{refund_pending_a.pk}/"
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["amount"] == "30.000"
        assert resp.data["status"] == "pending"
        assert resp.data["payment_amount"] == "120.000"
        assert resp.data["payment_method"] == "card_tpe"

    def test_cannot_access_other_tenant(
        self, client, owner_a, tenant_a,
        tenant_b, payment_paid_b, order_b,
    ):
        with tenant_context(tenant_b.id):
            refund_b = Refund.objects.create(
                tenant_id=tenant_b.id,
                payment=payment_paid_b,
                order=order_b,
                amount=Decimal("10.000"),
                reason="Test",
                status="pending",
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/finance/refunds/{refund_b.pk}/")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — création
# ---------------------------------------------------------------------------
class TestRefundCreate:

    def test_create_refund(
        self, client, owner_a, tenant_a, payment_paid_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/finance/refunds/",
            {
                "payment": str(payment_paid_a.pk),
                "amount": "25.000",
                "reason": "Retard de livraison",
                "reference": "REF-001",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["status"] == "pending"
        assert resp.data["amount"] == "25.000"
        # Vérifie l'order auto-dérivé du payment
        assert str(resp.data["order"]) == str(payment_paid_a.order_id)

    def test_create_exceeds_payment_fails(
        self, client, owner_a, tenant_a, payment_paid_a
    ):
        """amount > payment.amount → 400."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/finance/refunds/",
            {
                "payment": str(payment_paid_a.pk),
                "amount": "200.000",  # > 120
                "reason": "Trop",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_cumul_exceeds_fails(
        self, client, owner_a, tenant_a,
        payment_paid_a, refund_pending_a,
    ):
        """Existant 30 + nouveau 100 > 120 → 400."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/finance/refunds/",
            {
                "payment": str(payment_paid_a.pk),
                "amount": "100.000",  # 30 + 100 = 130 > 120
                "reason": "Trop cumulé",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_cross_tenant_payment_400(
        self, client, owner_a, tenant_a, payment_paid_b
    ):
        """TenantScopedPaymentField → 400 invalid pk."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/finance/refunds/",
            {
                "payment": str(payment_paid_b.pk),
                "amount": "10.000",
                "reason": "Hack",
            },
            format="json",
        )
        assert resp.status_code == 400
        assert not Refund.unscoped_objects.filter(
            reason="Hack"
        ).exists()

    def test_cashier_cannot_create(
        self, client, cashier_a, tenant_a, payment_paid_a
    ):
        """CASHIER n'a pas refunds.approve → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/finance/refunds/",
            {
                "payment": str(payment_paid_a.pk),
                "amount": "10.000",
                "reason": "Test",
            },
            format="json",
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Tests — workflow (approve/complete/reject)
# ---------------------------------------------------------------------------
class TestRefundWorkflow:

    def test_approve(
        self, client, owner_a, tenant_a, refund_pending_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/refunds/{refund_pending_a.pk}/approve/"
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "approved"

        refund_pending_a.refresh_from_db()
        assert refund_pending_a.status == Refund.Status.APPROVED
        assert refund_pending_a.processed_by_id == owner_a.id

    def test_approve_non_pending_fails(
        self, client, owner_a, tenant_a, refund_pending_a
    ):
        refund_pending_a.transition_to("approved", processed_by=owner_a)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/refunds/{refund_pending_a.pk}/approve/"
        )
        assert resp.status_code == 400

    def test_complete_from_approved(
        self, client, owner_a, tenant_a, refund_pending_a
    ):
        refund_pending_a.transition_to("approved", processed_by=owner_a)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/refunds/{refund_pending_a.pk}/complete/"
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "completed"
        assert resp.data["processed_at"] is not None

    def test_complete_from_pending_auto_approves(
        self, client, owner_a, tenant_a, refund_pending_a
    ):
        """Le service auto-approuve si PENDING → COMPLETED directement."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/refunds/{refund_pending_a.pk}/complete/"
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "completed"

    def test_complete_full_refund_marks_payment_refunded(
        self, client, owner_a, tenant_a, payment_paid_a, order_a
    ):
        """Si refund cumulé == payment.amount → Payment passe REFUNDED."""
        with tenant_context(tenant_a.id):
            full_refund = Refund.objects.create(
                tenant_id=tenant_a.id,
                payment=payment_paid_a,
                order=order_a,
                amount=Decimal("120.000"),
                reason="Remboursement total",
                status="pending",
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/refunds/{full_refund.pk}/complete/"
        )
        assert resp.status_code == 200, resp.content

        payment_paid_a.refresh_from_db()
        assert payment_paid_a.status == Payment.Status.REFUNDED

    def test_reject(
        self, client, owner_a, tenant_a, refund_pending_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/refunds/{refund_pending_a.pk}/reject/",
            {"reason": "Client n'a pas fourni de preuve"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "rejected"

        refund_pending_a.refresh_from_db()
        assert refund_pending_a.status == Refund.Status.REJECTED
        assert "preuve" in refund_pending_a.reason

    def test_cannot_reject_completed(
        self, client, owner_a, tenant_a, refund_pending_a
    ):
        RefundService = __import__(
            "apps.refunds.services", fromlist=["RefundService"]
        ).RefundService
        RefundService.process_refund(refund_pending_a, processed_by=owner_a)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/refunds/{refund_pending_a.pk}/reject/",
            {},
            format="json",
        )
        assert resp.status_code == 400

    def test_cashier_cannot_approve(
        self, client, cashier_a, tenant_a, refund_pending_a
    ):
        """CASHIER n'a pas refunds.approve → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/finance/refunds/{refund_pending_a.pk}/approve/"
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Tests — read-only enforcement
# ---------------------------------------------------------------------------
class TestRefundReadOnly:

    def test_patch_not_allowed(
        self, client, owner_a, tenant_a, refund_pending_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/finance/refunds/{refund_pending_a.pk}/",
            {"amount": "99999.000"},
            format="json",
        )
        assert resp.status_code == 405
        refund_pending_a.refresh_from_db()
        assert refund_pending_a.amount == Decimal("30.000")

    def test_delete_not_allowed(
        self, client, owner_a, tenant_a, refund_pending_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(
            f"/api/v1/finance/refunds/{refund_pending_a.pk}/"
        )
        assert resp.status_code == 405


# ---------------------------------------------------------------------------
# Tests — permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/finance/refunds/")
        assert resp.status_code == 401