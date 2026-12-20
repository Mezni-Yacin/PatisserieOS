"""Tests — RefundService."""

from decimal import Decimal

import pytest

from apps.core.exceptions import RefundError
from apps.core.models import tenant_context
from apps.payments.models import Payment
from apps.payments.services import PaymentService
from apps.refunds.models import Refund
from apps.refunds.services import RefundService


pytestmark = pytest.mark.django_db


# Réutilise les fixtures de test_payment_service via conftest ou import local
# (pytest résout les fixtures du module courant)


@pytest.fixture
def tenant():
    from apps.tenants.models import Tenant
    return Tenant.objects.create(
        name="T", slug="t-refund", email="t@x.tn",
        phone="+216 22 000 100",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def paid_payment(tenant):
    from apps.branches.models import Branch
    from apps.customers.models import Customer
    from apps.orders.models import Order

    with tenant_context(tenant.id):
        branch = Branch.objects.create(
            code="BR", name={"fr": "B"}, phone="+216 22 000 101",
            governorate="tunis", city="Tunis", address_line="X",
        )
        customer = Customer.objects.create(
            first_name="C", phone="+216 22 000 102",
        )
        order = Order.objects.create(
            tenant_id=tenant.id, branch=branch, customer=customer,
            order_number="ORD-REF-1", source="web", order_type="pickup",
            status="pending", payment_status="unpaid",
            subtotal=Decimal("100.000"), grand_total=Decimal("100.000"),
        )
        return PaymentService.record_payment(
            tenant_id=tenant.id,
            amount=Decimal("100.000"),
            payment_method="card_tpe",
            source_type="order",
            order=order,
            status="paid",
        )


class TestRefund:

    def test_create_refund_pending(self, tenant, paid_payment):
        with tenant_context(tenant.id):
            refund = RefundService.create_refund(
                payment=paid_payment,
                amount=Decimal("30.000"),
                reason="Produit non conforme",
            )
            assert refund.status == Refund.Status.PENDING
            assert refund.amount == Decimal("30.000")

    def test_cumul_exceeds_payment(self, tenant, paid_payment):
        with tenant_context(tenant.id):
            RefundService.create_refund(
                payment=paid_payment,
                amount=Decimal("70.000"),
                reason="R1",
            )
            with pytest.raises(RefundError):
                RefundService.create_refund(
                    payment=paid_payment,
                    amount=Decimal("50.000"),
                    reason="R2",
                )

    def test_full_refund_marks_payment_refunded(self, tenant, paid_payment):
        with tenant_context(tenant.id):
            refund = RefundService.create_refund(
                payment=paid_payment,
                amount=Decimal("100.000"),
                reason="Retour total",
            )
            RefundService.process_refund(refund)
            paid_payment.refresh_from_db()
            assert paid_payment.status == Payment.Status.REFUNDED

    def test_reject_refund(self, tenant, paid_payment):
        with tenant_context(tenant.id):
            refund = RefundService.create_refund(
                payment=paid_payment,
                amount=Decimal("50.000"),
                reason="Test",
            )
            RefundService.reject_refund(refund, reason="Non éligible")
            refund.refresh_from_db()
            assert refund.status == Refund.Status.REJECTED