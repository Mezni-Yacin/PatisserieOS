"""Tests API carts — CRUD + isolation + items."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.carts.models import Cart, CartItem
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.customers.models import Customer
from apps.permissions.models import Role, UserRole
from apps.products.models import Product
from apps.tenants.models import Tenant
from django.core.files.uploadedfile import SimpleUploadedFile

PNG_1X1 = (
    b'\x89PNG\r\n\x1a\n'
    b'\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89'
    b'\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4'
    b'\x00\x00\x00\x00IEND\xaeB`\x82'
)


pytestmark = pytest.mark.django_db


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def tenant_a():
    return Tenant.objects.create(
        name="Tenant A", slug="tenant-a",
        email="a@x.tn", phone="+216 22 170 170",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B", slug="tenant-b",
        email="b@x.tn", phone="+216 55 170 170",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 170 171",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 55 170 171",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-cart@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 170 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-cart@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 170 002",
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
            phone="+216 22 170 100",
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
            category=category_a, name={"fr": "Mille-feuille"},
            slug="mille-feuille", base_price="12.500", tax_rate="19.00",
        )


@pytest.fixture
def product_custom_a(tenant_a, category_a):
    with tenant_context(tenant_a.id):
        return Product.objects.create(
            category=category_a, name={"fr": "Gâteau anniversaire"},
            slug="gateau-anniversaire",
            base_price="50.000", tax_rate="19.00",
            product_type="custom_cake",
            is_customizable=True,
        )


@pytest.fixture
def cart_a(tenant_a, branch_a, customer_a):
    with tenant_context(tenant_a.id):
        return Cart.objects.create(
            branch=branch_a, customer=customer_a,
        )


@pytest.fixture
def cart_b(tenant_b, branch_b):
    with tenant_context(tenant_b.id):
        return Cart.objects.create(
            branch=branch_b,
            session_key="guest-test-b",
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
# Tests Cart
# ---------------------------------------------------------------------------
class TestCartAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, cart_a, cart_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/carts/")
        assert resp.status_code == 200, resp.content
        ids = [c["id"] for c in resp.data["results"]]
        assert str(cart_a.id) in ids
        assert str(cart_b.id) not in ids

    def test_create_cart(self, client, owner_a, tenant_a, branch_a, customer_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/carts/",
            {
                "branch": str(branch_a.pk),
                "customer": str(customer_a.pk),
                "notes": "Livrer avant 18h",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # Expiration auto +24h
        assert resp.data["expires_at"] is not None

    def test_create_cart_generates_session_key(
        self, client, owner_a, tenant_a, branch_a
    ):
        """Sans customer ni session_key → auto-gen."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/carts/",
            {"branch": str(branch_a.pk)},
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["session_key"].startswith("guest-")

    def test_cannot_use_branch_from_other_tenant(
        self, client, owner_a, tenant_a, branch_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/carts/",
            {"branch": str(branch_b.pk)},
            format="json",
        )
        assert resp.status_code == 400

    def test_my_cart_returns_404_when_none(
        self, client, owner_a, tenant_a, branch_a
    ):
        """GET my-cart → 404 si pas de panier actif."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"/api/v1/sales/carts/my-cart/?branch={branch_a.pk}"
        )
        assert resp.status_code == 404

    def test_my_cart_creates_with_post(
        self, client, owner_a, tenant_a, branch_a, customer_a
    ):
        """POST my-cart crée si le user a un Customer profile."""
        # Lier customer_a à owner_a
        customer_a.user = owner_a
        customer_a.save()

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/carts/my-cart/",
            {"branch": str(branch_a.pk)},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert str(resp.data["customer"]) == str(customer_a.pk)


# ---------------------------------------------------------------------------
# Tests CartItem
# ---------------------------------------------------------------------------
class TestCartItemAPI:

    def test_create_cart_item(
        self, client, owner_a, tenant_a, cart_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/cart-items/",
            {
                "cart": str(cart_a.pk),
                "product": str(product_a.pk),
                "quantity": 2,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # unit_price_snapshot auto-computé
        assert resp.data["unit_price_snapshot"] == "12.500"

    def test_duplicate_item_increments_quantity(
        self, client, owner_a, tenant_a, cart_a, product_a
    ):
        """Ajouter 2× le même produit → une seule ligne avec quantité cumulée."""
        with tenant_context(tenant_a.id):
            CartItem.objects.create(
                cart=cart_a, product=product_a, quantity=1,
                unit_price_snapshot=product_a.base_price,
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/cart-items/",
            {
                "cart": str(cart_a.pk),
                "product": str(product_a.pk),
                "quantity": 2,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["quantity"] == 3  # 1 + 2
        # Une seule ligne
        assert CartItem.unscoped_objects.filter(
            cart=cart_a, product=product_a
        ).count() == 1

    def test_custom_image_only_for_custom_cake(
        self, client, owner_a, tenant_a, cart_a, product_a
    ):
        """product_a est STANDARD → custom_image rejeté."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/sales/cart-items/",
            {
                "cart": str(cart_a.pk),
                "product": str(product_a.pk),
                "quantity": 1,
                "custom_image": "carts/test.jpg",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_custom_image_allowed_for_custom_cake(
        self, client, owner_a, tenant_a, cart_a, product_custom_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        image = SimpleUploadedFile(
            "test.png", PNG_1X1, content_type="image/png"
        )
        resp = client.post(
            "/api/v1/sales/cart-items/",
            {
                "cart": str(cart_a.pk),
                "product": str(product_custom_a.pk),
                "quantity": 1,
                "custom_image": image,
                "custom_message": "Joyeux anniversaire",
            },
            format="multipart",
        )
        assert resp.status_code == 201, resp.content

    def test_list_items_scoped_to_tenant(
        self, client, owner_a, tenant_a, cart_a, product_a
    ):
        with tenant_context(tenant_a.id):
            CartItem.objects.create(
                cart=cart_a, product=product_a, quantity=1,
                unit_price_snapshot=product_a.base_price,
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/cart-items/")
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 1


# ---------------------------------------------------------------------------
# Tests permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_cashier_can_view_carts(
        self, client, cashier_a, tenant_a
    ):
        """CASHIER a carts.view."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/sales/carts/")
        assert resp.status_code == 200

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/sales/carts/")
        assert resp.status_code == 401