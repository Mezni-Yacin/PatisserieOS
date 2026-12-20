"""Tests — LoyaltyService."""

from decimal import Decimal

import pytest

from apps.core.exceptions import BusinessError
from apps.core.models import tenant_context
from apps.customers.models import Customer
from apps.loyalty.models import LoyaltyAccount, LoyaltyProgram, LoyaltyTransaction
from apps.loyalty.services import LoyaltyService


pytestmark = pytest.mark.django_db


@pytest.fixture
def tenant():
    from apps.tenants.models import Tenant
    return Tenant.objects.create(
        name="T", slug="t-loyalty", email="t@x.tn",
        phone="+216 22 000 200",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def program(tenant):
    with tenant_context(tenant.id):
        return LoyaltyProgram.objects.create(
            tenant_id=tenant.id,
            name={"fr": "Programme"},
            points_per_tnd=Decimal("10.00"),    # 10 pts / 1000 TND
            tnd_per_point=Decimal("0.0100"),
            min_redeem_points=100,
        )


@pytest.fixture
def customer(tenant):
    with tenant_context(tenant.id):
        return Customer.objects.create(
            first_name="C", phone="+216 22 000 201",
        )


class TestLoyalty:

    def test_create_account(self, tenant, program, customer):
        with tenant_context(tenant.id):
            acc = LoyaltyService.get_or_create_account(customer=customer)
            assert acc.points_balance == 0
            assert acc.tier == "bronze"

    def test_award_points(self, tenant, program, customer):
        from apps.branches.models import Branch
        from apps.orders.models import Order

        with tenant_context(tenant.id):
            branch = Branch.objects.create(
                code="BL", name={"fr": "B"}, phone="+216 22 000 202",
                governorate="tunis", city="Tunis", address_line="X",
            )
            # ✅ deposit_required et deposit_paid alignés sur grand_total
            order = Order.objects.create(
                tenant_id=tenant.id, branch=branch, customer=customer,
                order_number="ORD-LOY-1", source="web", order_type="pickup",
                status="pending", payment_status="paid",
                subtotal=Decimal("500.000"),
                grand_total=Decimal("500.000"),
                deposit_required=Decimal("500.000"),   # ← ajouté
                deposit_paid=Decimal("500.000"),
            )
            tx = LoyaltyService.award_order_points(order)
            assert tx is not None
            assert tx.points_delta == 5  # (500/1000)*10 = 5

            acc = LoyaltyAccount.objects.get(customer=customer)
            assert acc.points_balance == 5
            assert acc.lifetime_points == 5

    def test_redeem_insufficient_balance(self, tenant, program, customer):
        with tenant_context(tenant.id):
            acc = LoyaltyService.get_or_create_account(customer=customer)
            with pytest.raises(BusinessError):
                LoyaltyService.redeem_points(account=acc, points=100)

    def test_redeem_below_minimum(self, tenant, program, customer):
        with tenant_context(tenant.id):
            acc = LoyaltyService.get_or_create_account(customer=customer)
            # Crédite 50 points (< min_redeem_points=100)
            LoyaltyService._record_transaction(
                account=acc,
                transaction_type=LoyaltyTransaction.TransactionType.EARN,
                points_delta=50,
            )
            with pytest.raises(BusinessError):
                LoyaltyService.redeem_points(account=acc, points=50)