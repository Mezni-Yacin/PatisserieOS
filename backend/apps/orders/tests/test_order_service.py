"""Tests d'intégration — OrderService.create_from_cart()."""

from decimal import Decimal

import pytest

from apps.branches.models import Branch
from apps.carts.models import Cart, CartItem
from apps.categories.models import Category
from apps.core.exceptions import CartEmptyError, ProductUnavailableError
from apps.core.models import tenant_context
from apps.customers.models import Customer
from apps.orders.models import Order
from apps.orders.services import OrderService
from apps.products.models import Product
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Fixtures locales
# ---------------------------------------------------------------------------
@pytest.fixture
def tenant():
    return Tenant.objects.create(
        name="Pâtisserie Test",
        slug="test",
        email="test@x.tn",
        phone="+216 22 100 100",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch(tenant):
    with tenant_context(tenant.id):
        return Branch.objects.create(
            code="TEST-1",
            name={"fr": "Test"},
            phone="+216 22 100 101",
            governorate="tunis",
            city="Tunis",
            address_line="Rue Test",
        )


@pytest.fixture
def category(tenant):
    with tenant_context(tenant.id):
        return Category.objects.create(
            name={"fr": "Gâteaux"},
            slug="gateaux",
        )


@pytest.fixture
def product(tenant, category):
    with tenant_context(tenant.id):
        return Product.objects.create(
            category=category,
            name={"fr": "Mille-feuille"},
            slug="mille-feuille",
            base_price=Decimal("11.900"),
            tax_rate=Decimal("19.00"),
            is_active=True,
            is_available_online=True,
            is_available_pos=True,
        )


@pytest.fixture
def customer(tenant):
    with tenant_context(tenant.id):
        return Customer.objects.create(
            first_name="Jean",
            last_name="Dupont",
            phone="+216 22 100 200",
        )


@pytest.fixture
def cart(tenant, branch, customer):
    with tenant_context(tenant.id):
        return Cart.objects.create(
            customer=customer,
            branch=branch,
        )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
class TestCreateFromCart:

    def test_happy_path_pickup(self, tenant, cart, product):
        """Panier → commande PICKUP avec un seul produit."""
        with tenant_context(tenant.id):
            CartItem.objects.create(
                cart=cart,
                product=product,
                quantity=2,
                unit_price_snapshot=product.base_price,
            )

            order = OrderService.create_from_cart(
                cart,
                source=Order.Source.WEB,
                order_type=Order.OrderType.PICKUP,
            )

            # Montants
            assert order.subtotal == Decimal("20.000")       # 2×11.9/1.19
            assert order.tax_total == Decimal("3.800")
            assert order.fiscal_stamp_amount == Decimal("1.000")
            assert order.grand_total == Decimal("24.800")    # 20 + 3.8 + 1
            assert order.delivery_fee == Decimal("0.000")
            assert order.discount_total == Decimal("0.000")

            # Statut
            assert order.status == Order.Status.PENDING
            assert order.payment_status == Order.PaymentStatus.UNPAID

            # Ligne
            assert order.items.count() == 1
            item = order.items.first()
            assert item.quantity == 2
            assert item.unit_price == Decimal("11.900")
            assert item.line_total == Decimal("23.800")
            assert item.tax_rate == Decimal("19.00")

            # Panier supprimé
            assert not Cart.objects.filter(pk=cart.pk).exists()

    def test_empty_cart_raises(self, tenant, cart):
        with tenant_context(tenant.id):
            with pytest.raises(CartEmptyError):
                OrderService.create_from_cart(
                    cart,
                    source=Order.Source.WEB,
                    order_type=Order.OrderType.PICKUP,
                )

    def test_inactive_product_raises(self, tenant, cart, product):
        with tenant_context(tenant.id):
            CartItem.objects.create(
                cart=cart,
                product=product,
                quantity=1,
                unit_price_snapshot=product.base_price,
            )
            product.is_active = False
            product.save()

            with pytest.raises(ProductUnavailableError):
                OrderService.create_from_cart(
                    cart,
                    source=Order.Source.WEB,
                    order_type=Order.OrderType.PICKUP,
                )

    def test_idempotency(self, tenant, cart, product, branch, customer):
        """Deux appels avec la même clé retournent la même commande."""
        key = "test-idempotency-key"

        with tenant_context(tenant.id):
            CartItem.objects.create(
                cart=cart,
                product=product,
                quantity=1,
                unit_price_snapshot=product.base_price,
            )
            order1 = OrderService.create_from_cart(
                cart,
                source=Order.Source.WEB,
                order_type=Order.OrderType.PICKUP,
                idempotency_key=key,
            )

            # Deuxième appel sur un panier fraîchement créé
            cart2 = Cart.objects.create(customer=customer, branch=branch)
            CartItem.objects.create(
                cart=cart2,
                product=product,
                quantity=1,
                unit_price_snapshot=product.base_price,
            )
            order2 = OrderService.create_from_cart(
                cart2,
                source=Order.Source.WEB,
                order_type=Order.OrderType.PICKUP,
                idempotency_key=key,
            )

            assert order1.pk == order2.pk

    def test_transition_to_confirmed(self, tenant, cart, product):
        with tenant_context(tenant.id):
            CartItem.objects.create(
                cart=cart,
                product=product,
                quantity=1,
                unit_price_snapshot=product.base_price,
            )
            order = OrderService.create_from_cart(
                cart,
                source=Order.Source.WEB,
                order_type=Order.OrderType.PICKUP,
            )

            order = OrderService.transition_to(order, "confirmed")
            assert order.status == "confirmed"
            assert order.status_history.count() == 1
            hist = order.status_history.first()
            assert hist.from_status == "pending"
            assert hist.to_status == "confirmed"