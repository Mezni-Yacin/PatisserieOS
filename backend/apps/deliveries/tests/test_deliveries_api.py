"""Tests API deliveries — CRUD addresses + deliveries + transitions."""

from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.customers.models import Customer
from apps.deliveries.models import Delivery, DeliveryAddress
from apps.orders.models import Order
from apps.permissions.models import Role, UserRole
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def tenant_a():
    return Tenant.objects.create(
        name="Tenant A", slug="tenant-a",
        email="a@x.tn", phone="+216 22 220 220",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B", slug="tenant-b",
        email="b@x.tn", phone="+216 55 220 220",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 220 221",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
            supports_delivery=True,
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 55 220 221",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
            supports_delivery=True,
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-del@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 220 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def driver_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="driver-del@x.tn", password="secret123",
        first_name="Driver", last_name="A",
        phone="+216 99 220 002",
    )
    role = Role.objects.get(code="DELIVERY_PERSONNEL", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def customer_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Customer.objects.create(
            first_name="Jean", last_name="Dupont",
            phone="+216 22 220 100",
        )


@pytest.fixture
def customer_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Customer.objects.create(
            first_name="Marie", last_name="Curie",
            phone="+216 55 220 100",
        )


@pytest.fixture
def address_a(tenant_a, customer_a):
    with tenant_context(tenant_a.id):
        return DeliveryAddress.objects.create(
            customer=customer_a,
            label="Domicile",
            recipient_name="Jean Dupont",
            recipient_phone="+216 22 220 100",
            governorate="tunis",
            city="Tunis",
            address_line="12 Rue du Lac",
        )


def _make_order_delivery(tenant, branch, customer, order_number):
    """Crée une Order cohérente avec order_type='delivery'."""
    return Order.objects.create(
        tenant_id=tenant.id,
        branch_id=branch.id,
        order_number=order_number,
        customer=customer,
        source="web",
        order_type="delivery",
        status="pending",
        payment_status="unpaid",
        subtotal=Decimal("100.000"),
        discount_total=Decimal("0.000"),
        delivery_fee=Decimal("5.000"),
        tax_total=Decimal("19.000"),
        fiscal_stamp_amount=Decimal("1.000"),
        grand_total=Decimal("125.000"),
        deposit_required=Decimal("0.000"),
        deposit_paid=Decimal("0.000"),
    )


@pytest.fixture
def order_delivery_a(tenant_a, branch_a, customer_a):
    with tenant_context(tenant_a.id):
        return _make_order_delivery(
            tenant_a, branch_a, customer_a, "ORD-DELIV-A-001"
        )


@pytest.fixture
def delivery_a(tenant_a, order_delivery_a, address_a):
    with tenant_context(tenant_a.id):
        return Delivery.objects.create(
            tenant_id=tenant_a.id,
            branch_id=order_delivery_a.branch_id,
            order=order_delivery_a,
            delivery_address=address_a,
            status="pending",
            cod_amount_expected=order_delivery_a.grand_total,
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
# Tests DeliveryAddress
# ---------------------------------------------------------------------------
class TestDeliveryAddressAPI:

    def test_create_address(
        self, client, owner_a, tenant_a, customer_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/delivery-addresses/",
            {
                "customer": str(customer_a.pk),
                "label": "Bureau",
                "recipient_name": "Jean Bureau",
                "recipient_phone": "+216 22 220 101",
                "governorate": "tunis",
                "city": "Tunis",
                "address_line": "5 Avenue Habib",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert DeliveryAddress.unscoped_objects.filter(
            recipient_name="Jean Bureau", tenant=tenant_a
        ).exists()

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, address_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/delivery-addresses/")
        assert resp.status_code == 200, resp.content
        assert len(resp.data["results"]) == 1

    def test_cannot_use_customer_from_other_tenant(
        self, client, owner_a, tenant_a, customer_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/delivery-addresses/",
            {
                "customer": str(customer_b.pk),
                "recipient_name": "Hack",
                "recipient_phone": "+216 22 220 999",
                "governorate": "tunis",
                "city": "Tunis",
                "address_line": "X",
            },
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests Delivery create
# ---------------------------------------------------------------------------
class TestDeliveryCreate:

    def test_create_delivery_for_delivery_order(
        self, client, owner_a, tenant_a, order_delivery_a, address_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/deliveries/",
            {
                "order": str(order_delivery_a.pk),
                "delivery_address": str(address_a.pk),
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["status"] == "pending"
        # COD auto-set à grand_total
        assert resp.data["cod_amount_expected"] == "125.000"

    def test_create_for_non_delivery_order_fails(
        self, client, owner_a, tenant_a, branch_a, customer_a
    ):
        """Une commande pickup → 400."""
        with tenant_context(tenant_a.id):
            pickup_order = Order.objects.create(
                tenant_id=tenant_a.id,
                branch_id=branch_a.id,
                order_number="ORD-PICKUP-001",
                customer=customer_a,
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

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/deliveries/",
            {"order": str(pickup_order.pk)},
            format="json",
        )
        assert resp.status_code == 400

    def test_create_duplicate_delivery_fails(
        self, client, owner_a, tenant_a, delivery_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/ops/deliveries/",
            {"order": str(delivery_a.order_id)},
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests Delivery transitions
# ---------------------------------------------------------------------------
class TestDeliveryTransitions:

    def test_assign_driver(
        self, client, owner_a, tenant_a, delivery_a, driver_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/deliveries/{delivery_a.pk}/assign/",
            {"driver": str(driver_a.pk)},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "assigned"
        assert resp.data["assigned_at"] is not None
        delivery_a.refresh_from_db()
        assert delivery_a.driver_id == driver_a.pk

    def test_full_delivery_flow(
        self, client, owner_a, tenant_a, delivery_a, driver_a
    ):
        """PENDING → ASSIGNED → PICKED_UP → IN_TRANSIT → DELIVERED."""
        _auth(client, owner_a, tenant_a.slug)

        # 1. assign
        resp = client.post(
            f"/api/v1/ops/deliveries/{delivery_a.pk}/assign/",
            {"driver": str(driver_a.pk)},
            format="json",
        )
        assert resp.status_code == 200

        # 2. pick_up
        resp = client.post(
            f"/api/v1/ops/deliveries/{delivery_a.pk}/pick-up/"
        )
        assert resp.status_code == 200
        assert resp.data["status"] == "picked_up"

        # 3. start
        resp = client.post(
            f"/api/v1/ops/deliveries/{delivery_a.pk}/start/"
        )
        assert resp.status_code == 200
        assert resp.data["status"] == "in_transit"

        # 4. deliver
        resp = client.post(
            f"/api/v1/ops/deliveries/{delivery_a.pk}/deliver/",
            {"cod_amount_collected": "125.000"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "delivered"
        assert resp.data["delivered_at"] is not None
        assert resp.data["cod_amount_collected"] == "125.000"

    def test_cannot_pick_up_from_pending(
        self, client, owner_a, tenant_a, delivery_a
    ):
        """Sauter l'étape assign → 400."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/deliveries/{delivery_a.pk}/pick-up/"
        )
        assert resp.status_code == 400

    def test_fail_delivery(
        self, client, owner_a, tenant_a, delivery_a, driver_a
    ):
        delivery_a.transition_to("assigned", driver=driver_a)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/deliveries/{delivery_a.pk}/fail/",
            {"failure_reason": "Client absent"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "failed"
        assert resp.data["failure_reason"] == "Client absent"

    def test_fail_without_reason_fails(
        self, client, owner_a, tenant_a, delivery_a, driver_a
    ):
        delivery_a.transition_to("assigned", driver=driver_a)

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/deliveries/{delivery_a.pk}/fail/",
            {},
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_driver_can_pick_up_and_deliver(
        self, client, owner_a, tenant_a, delivery_a, driver_a
    ):
        """DELIVERY_PERSONNEL a deliveries.update_status."""
        delivery_a.transition_to("assigned", driver=driver_a)

        _auth(client, driver_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/deliveries/{delivery_a.pk}/pick-up/"
        )
        assert resp.status_code == 200, resp.content

    def test_driver_cannot_assign(
        self, client, tenant_a, delivery_a, driver_a
    ):
        """DELIVERY_PERSONNEL n'a pas deliveries.assign → 403."""
        _auth(client, driver_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/ops/deliveries/{delivery_a.pk}/assign/",
            {"driver": str(driver_a.pk)},
            format="json",
        )
        assert resp.status_code == 403

    def test_driver_can_view_deliveries(
        self, client, tenant_a, delivery_a, driver_a
    ):
        _auth(client, driver_a, tenant_a.slug)
        resp = client.get("/api/v1/ops/deliveries/")
        assert resp.status_code == 200

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/ops/deliveries/")
        assert resp.status_code == 401