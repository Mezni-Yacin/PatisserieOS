"""Tests — PaymentService."""

from decimal import Decimal

import pytest

from apps.branches.models import Branch
from apps.core.exceptions import PaymentError
from apps.core.models import tenant_context
from apps.customers.models import Customer
from apps.orders.models import Order
from apps.payments.models import Payment
from apps.payments.services import PaymentService
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db


@pytest.fixture
def tenant():
    return Tenant.objects.create(
        name="T", slug="t", email="t@x.tn",
        phone="+216 22 000 000",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def order(tenant):
    with tenant_context(tenant.id):
        branch = Branch.objects.create(
            code="B1", name={"fr": "B"}, phone="+216 22 000 001",
            governorate="tunis", city="Tunis", address_line="X",
        )
        customer = Customer.objects.create(
            first_name="C", phone="+216 22 000 002",
        )
        # ✅ FIX — grand_total = subtotal + tax_total (+ stamp + delivery - discount)
        return Order.objects.create(
            tenant_id=tenant.id,
            branch=branch,
            customer=customer,
            order_number="ORD-TEST-0001",
            source="web",
            order_type="pickup",
            status="pending",
            payment_status="unpaid",
            subtotal=Decimal("100.000"),
            tax_total=Decimal("19.000"),
            grand_total=Decimal("119.000"),
        )


class TestRecordPayment:

    def test_full_payment_marks_order_paid(self, tenant, order):
        with tenant_context(tenant.id):
            payment = PaymentService.record_payment(
                tenant_id=tenant.id,
                amount=Decimal("119.000"),
                payment_method="card_tpe",
                source_type="order",
                order=order,
                status="paid",
            )
            order.refresh_from_db()
            assert payment.status == Payment.Status.PAID
            assert payment.paid_at is not None
            assert order.payment_status == Order.PaymentStatus.PAID

    def test_partial_payment_marks_partially_paid(self, tenant, order):
        with tenant_context(tenant.id):
            PaymentService.record_payment(
                tenant_id=tenant.id,
                amount=Decimal("50.000"),
                payment_method="cash",
                source_type="order",
                order=order,
                status="paid",
            )
            order.refresh_from_db()
            assert order.payment_status == Order.PaymentStatus.PARTIALLY_PAID

    def test_idempotency(self, tenant, order):
        with tenant_context(tenant.id):
            key = "pay-test-1"
            p1 = PaymentService.record_payment(
                tenant_id=tenant.id,
                amount=Decimal("50.000"),
                payment_method="cash",
                source_type="order",
                order=order,
                status="paid",
                idempotency_key=key,
            )
            p2 = PaymentService.record_payment(
                tenant_id=tenant.id,
                amount=Decimal("50.000"),
                payment_method="cash",
                source_type="order",
                order=order,
                status="paid",
                idempotency_key=key,
            )
            assert p1.pk == p2.pk
            assert Payment.unscoped_objects.filter(idempotency_key=key).count() == 1

    def test_zero_amount_rejected(self, tenant, order):
        with tenant_context(tenant.id):
            with pytest.raises(PaymentError):
                PaymentService.record_payment(
                    tenant_id=tenant.id,
                    amount=Decimal("0.000"),
                    payment_method="cash",
                    source_type="order",
                    order=order,
                )

    def test_mark_pending_as_paid(self, tenant, order):
        with tenant_context(tenant.id):
            p = PaymentService.record_payment(
                tenant_id=tenant.id,
                amount=Decimal("119.000"),
                payment_method="online_gateway",
                source_type="order",
                order=order,
                status="pending",
            )
            order.refresh_from_db()
            assert order.payment_status == Order.PaymentStatus.UNPAID

            p = PaymentService.mark_paid(p)
            order.refresh_from_db()
            assert p.status == Payment.Status.PAID
            assert order.payment_status == Order.PaymentStatus.PAID