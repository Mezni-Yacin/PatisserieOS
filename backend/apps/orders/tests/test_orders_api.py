"""Tests API orders — list/retrieve + from_cart + confirm/cancel."""

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.carts.models import Cart, CartItem
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.customers.models import Customer
from apps.orders.models import Order
from apps.permissions.models import Role, UserRole
from apps.products.models import Product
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
        phone="+216 22 180 180",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 180 180",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1",
            name={"fr": "Lac 1"},
            phone="+216 22 180 181",
            governorate="tunis",
            city="Tunis",
            address_line="Rue du Lac",
            supports_pickup=True,
            supports_delivery=True,
            supports_pos=True,
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1",
            name={"fr": "Menzah"},
            phone="+216 55 180 181",
            governorate="tunis",
            city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-ord@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="A",
        phone="+216 99 180 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-ord@x.tn",
        password="secret123",
        first_name="Cashier",
        last_name="A",
        phone="+216 99 180 002",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def pastry_chef_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="chef-ord@x.tn",
        password="secret123",
        first_name="Chef",
        last_name="A",
        phone="+216 99 180 003",
    )
    role = Role.objects.get(code="PASTRY_CHEF", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def customer_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Customer.objects.create(
            first_name="Jean", last_name="Dupont",
            phone="+216 22 180 100",
            email="jean-ord@x.tn",
        )


@pytest.fixture
def customer_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Customer.objects.create(
            first_name="Marie", last_name="Curie",
            phone="+216 55 180 100",
        )


@pytest.fixture
def category_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Category.objects.create(
            name={"fr": "Gâteaux"}, slug="gateaux",
        )


@pytest.fixture
def product_a(tenant_a, category_a):
    with tenant_context(tenant_a.id):
        return Product.objects.create(
            category=category_a,
            name={"fr": "Mille-feuille"},
            slug="mille-feuille",
            base_price="11.900",
            tax_rate="19.00",
            is_active=True,
            is_available_online=True,
            is_available_pos=True,
        )


@pytest.fixture
def cart_a(tenant_a, branch_a, customer_a, product_a):
    #                                                    ^^^^^^^^^ injecté
    with tenant_context(tenant_a.id):
        cart = Cart.objects.create(
            branch=branch_a,
            customer=customer_a,
            expires_at=timezone.now() + timedelta(hours=24),
        )
        CartItem.objects.create(
            cart=cart,
            product=product_a,
            quantity=2,
            unit_price_snapshot=product_a.base_price,
        )
        return cart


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


def _make_order(tenant, branch, customer, **overrides):
    """Helper : crée une commande cohérente (respecte Order.clean())."""
    defaults = {
        "tenant_id": tenant.id,
        "branch_id": branch.id,
        "order_number": f"ORD-TEST-{uuid.uuid4().hex[:6].upper()}",
        "customer": customer,
        "source": "web",
        "order_type": "pickup",
        "status": "pending",
        "payment_status": "unpaid",
        "subtotal": Decimal("100.000"),
        "discount_total": Decimal("0.000"),
        "delivery_fee": Decimal("0.000"),
        "tax_total": Decimal("19.000"),
        "fiscal_stamp_amount": Decimal("1.000"),
        "grand_total": Decimal("120.000"),
        "deposit_required": Decimal("0.000"),
        "deposit_paid": Decimal("0.000"),
    }
    defaults.update(overrides)
    return Order.objects.create(**defaults)


# ---------------------------------------------------------------------------
# Tests — list/retrieve
# ---------------------------------------------------------------------------
class TestOrderList:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, branch_a, customer_a,
        tenant_b, branch_b, customer_b,
    ):
        with tenant_context(tenant_a.id):
            order_a = _make_order(tenant_a, branch_a, customer_a)
        with tenant_context(tenant_b.id):
            order_b = _make_order(tenant_b, branch_b, customer_b)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/orders/")
        assert resp.status_code == 200, resp.content
        nums = [o["order_number"] for o in resp.data["results"]]
        assert order_a.order_number in nums
        assert order_b.order_number not in nums

    def test_retrieve_with_items_and_status_history(
        self, client, owner_a, tenant_a, branch_a, customer_a
    ):
        with tenant_context(tenant_a.id):
            order = _make_order(tenant_a, branch_a, customer_a)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/sales/orders/{order.pk}/")
        assert resp.status_code == 200, resp.content
        assert resp.data["order_number"] == order.order_number
        assert "items" in resp.data
        assert "status_history" in resp.data
        assert resp.data["grand_total"] == "120.000"

    def test_cannot_retrieve_other_tenant_order(
        self, client, owner_a, tenant_a,
        tenant_b, branch_b, customer_b,
    ):
        with tenant_context(tenant_b.id):
            order_b = _make_order(tenant_b, branch_b, customer_b)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/sales/orders/{order_b.pk}/")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — from_cart
# ---------------------------------------------------------------------------
class TestOrderFromCart:

    def test_from_cart_creates_order(
        self, client, owner_a, tenant_a, cart_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/orders/from-cart/",
            {
                "cart_id": str(cart_a.pk),
                "source": "web",
                "order_type": "pickup",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # Vérifie qu'une commande existe en DB
        assert Order.unscoped_objects.filter(
            tenant=tenant_a, customer=cart_a.customer
        ).exists()
        # Le panier est supprimé
        assert not Cart.unscoped_objects.filter(pk=cart_a.pk).exists()

    def test_from_cart_with_idempotency_key(
        self, client, owner_a, tenant_a, branch_a, customer_a, product_a
    ):
        """Deux appels avec la même clé → retourne la même commande."""
        with tenant_context(tenant_a.id):
            cart1 = Cart.objects.create(
                branch=branch_a, customer=customer_a,
                expires_at=timezone.now() + timedelta(hours=24),
            )
            CartItem.objects.create(
                cart=cart1, product=product_a, quantity=1,
                unit_price_snapshot=product_a.base_price,
            )
            cart2 = Cart.objects.create(
                branch=branch_a, customer=customer_a,
                expires_at=timezone.now() + timedelta(hours=24),
            )
            CartItem.objects.create(
                cart=cart2, product=product_a, quantity=1,
                unit_price_snapshot=product_a.base_price,
            )

        _auth(client, owner_a, tenant_a.slug)
        resp1 = client.post(
            "/api/v1/sales/orders/from-cart/",
            {
                "cart_id": str(cart1.pk),
                "source": "web",
                "order_type": "pickup",
                "idempotency_key": "KEY-1",
            },
            format="json",
        )
        assert resp1.status_code == 201, resp1.content
        order1_id = resp1.data["id"]

        resp2 = client.post(
            "/api/v1/sales/orders/from-cart/",
            {
                "cart_id": str(cart2.pk),
                "source": "web",
                "order_type": "pickup",
                "idempotency_key": "KEY-1",
            },
            format="json",
        )
        assert resp2.status_code == 201, resp2.content
        assert resp2.data["id"] == order1_id  # même commande
        # Une seule commande créée
        assert Order.unscoped_objects.filter(
            tenant=tenant_a, idempotency_key="KEY-1"
        ).count() == 1

    def test_from_cart_empty_cart_fails(
        self, client, owner_a, tenant_a, branch_a, customer_a
    ):
        with tenant_context(tenant_a.id):
            empty_cart = Cart.objects.create(
                branch=branch_a, customer=customer_a,
                expires_at=timezone.now() + timedelta(hours=24),
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/orders/from-cart/",
            {
                "cart_id": str(empty_cart.pk),
                "source": "web",
                "order_type": "pickup",
            },
            format="json",
        )
        assert resp.status_code == 400
        assert "vide" in str(resp.data).lower()

    def test_from_cart_not_found(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/orders/from-cart/",
            {
                "cart_id": str(uuid.uuid4()),
                "source": "web",
                "order_type": "pickup",
            },
            format="json",
        )
        assert resp.status_code == 404

    def test_from_cart_cross_tenant_cart_404(
        self, client, owner_a, tenant_a,
        tenant_b, branch_b, customer_b,
    ):
        """Un panier d'un autre tenant → 404 (TenantManager)."""
        with tenant_context(tenant_b.id):
            cart_b = Cart.objects.create(
                branch=branch_b, customer=customer_b,
                expires_at=timezone.now() + timedelta(hours=24),
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/orders/from-cart/",
            {
                "cart_id": str(cart_b.pk),
                "source": "web",
                "order_type": "pickup",
            },
            format="json",
        )
        assert resp.status_code == 404

    def test_cashier_can_create_order(
        self, client, cashier_a, tenant_a, branch_a, customer_a, product_a
    ):
        with tenant_context(tenant_a.id):
            cart = Cart.objects.create(
                branch=branch_a, customer=customer_a,
                expires_at=timezone.now() + timedelta(hours=24),
            )
            CartItem.objects.create(
                cart=cart, product=product_a, quantity=1,
                unit_price_snapshot=product_a.base_price,
            )

        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/orders/from-cart/",
            {
                "cart_id": str(cart.pk),
                "source": "phone",
                "order_type": "pickup",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content


# ---------------------------------------------------------------------------
# Tests — confirm / cancel
# ---------------------------------------------------------------------------
class TestOrderTransitions:

    def test_confirm_order(
        self, client, owner_a, tenant_a, branch_a, customer_a
    ):
        with tenant_context(tenant_a.id):
            order = _make_order(tenant_a, branch_a, customer_a)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"/api/v1/sales/orders/{order.pk}/confirm/")
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "confirmed"
        # Une entrée dans le journal
        assert len(resp.data["status_history"]) == 1

    def test_confirm_twice_fails(
        self, client, owner_a, tenant_a, branch_a, customer_a
    ):
        with tenant_context(tenant_a.id):
            order = _make_order(
                tenant_a, branch_a, customer_a, status="confirmed"
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"/api/v1/sales/orders/{order.pk}/confirm/")
        assert resp.status_code == 400  # InvalidTransitionError

    def test_cancel_order(
        self, client, owner_a, tenant_a, branch_a, customer_a
    ):
        with tenant_context(tenant_a.id):
            order = _make_order(tenant_a, branch_a, customer_a)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/orders/{order.pk}/cancel/",
            {"reason": "Client a changé d'avis"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "cancelled"

    def test_cancel_without_reason_fails(
        self, client, owner_a, tenant_a, branch_a, customer_a
    ):
        with tenant_context(tenant_a.id):
            order = _make_order(tenant_a, branch_a, customer_a)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/orders/{order.pk}/cancel/",
            {},
            format="json",
        )
        assert resp.status_code == 400

    def test_cashier_can_confirm(
        self, client, cashier_a, tenant_a, branch_a, customer_a
    ):
        """CASHIER a orders.confirm dans le seed."""
        with tenant_context(tenant_a.id):
            order = _make_order(tenant_a, branch_a, customer_a)

        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(f"/api/v1/sales/orders/{order.pk}/confirm/")
        assert resp.status_code == 200, resp.content

    def test_cashier_cannot_cancel(
        self, client, cashier_a, tenant_a, branch_a, customer_a
    ):
        """CASHIER n'a pas orders.cancel dans le seed → 403."""
        with tenant_context(tenant_a.id):
            order = _make_order(tenant_a, branch_a, customer_a)

        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/sales/orders/{order.pk}/cancel/",
            {"reason": "Test"},
            format="json",
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Tests — permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_pastry_chef_can_view_only(
        self, client, pastry_chef_a, tenant_a, branch_a, customer_a
    ):
        """PASTRY_CHEF a orders.view mais pas orders.create."""
        with tenant_context(tenant_a.id):
            order = _make_order(tenant_a, branch_a, customer_a)

        _auth(client, pastry_chef_a, tenant_a.slug)

        # Peut lister
        resp = client.get("/api/v1/sales/orders/")
        assert resp.status_code == 200

        # Ne peut PAS créer
        resp = client.post(
            "/api/v1/sales/orders/from-cart/",
            {"cart_id": str(uuid.uuid4()), "source": "web", "order_type": "pickup"},
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/sales/orders/")
        assert resp.status_code == 401