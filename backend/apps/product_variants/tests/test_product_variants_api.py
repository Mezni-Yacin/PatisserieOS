"""Tests API product_variants — CRUD + isolation + set-default."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.product_variants.models import ProductVariant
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
        phone="+216 22 150 150",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 150 150",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1",
            name={"fr": "Lac 1"},
            phone="+216 22 150 151",
            governorate="tunis",
            city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-var@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="A",
        phone="+216 99 150 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-var@x.tn",
        password="secret123",
        first_name="Cashier",
        last_name="A",
        phone="+216 99 150 002",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def category_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Category.objects.create(
            name={"fr": "Gâteaux"}, slug="gateaux",
        )


@pytest.fixture
def category_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Category.objects.create(
            name={"fr": "Pâtisseries"}, slug="patisseries",
        )


@pytest.fixture
def product_a(tenant_a, category_a):
    with tenant_context(tenant_a.id):
        return Product.objects.create(
            category=category_a,
            name={"fr": "Mille-feuille"},
            slug="mille-feuille",
            base_price="12.500",
            tax_rate="19.00",
        )


@pytest.fixture
def product_b(tenant_b, category_b):
    with tenant_context(tenant_b.id):
        return Product.objects.create(
            category=category_b,
            name={"fr": "Baklava"},
            slug="baklava",
            base_price="8.000",
            tax_rate="19.00",
        )


@pytest.fixture
def variant_a(tenant_a, product_a):
    with tenant_context(tenant_a.id):
        return ProductVariant.objects.create(
            product=product_a,
            name={"fr": "6 parts"},
            sku="MF-6P",
            price="12.500",
            servings=6,
            is_default=True,
        )


@pytest.fixture
def variant_b(tenant_b, product_b):
    with tenant_context(tenant_b.id):
        return ProductVariant.objects.create(
            product=product_b,
            name={"fr": "Baklava 6P"},
            sku="BK-6P",
            price="8.000",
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
# Tests
# ---------------------------------------------------------------------------
class TestProductVariantAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, variant_a, variant_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/catalog/variants/")
        assert resp.status_code == 200, resp.content
        skus = [v["sku"] for v in resp.data["results"]]
        assert "MF-6P" in skus
        assert "BK-6P" not in skus

    def test_create_variant(self, client, owner_a, tenant_a, product_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/variants/",
            {
                "product": str(product_a.pk),
                "name": {"fr": "12 parts"},
                "sku": "mf-12p",  # lowercase → normalisé UPPER
                "price": "22.000",
                "servings": 12,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        v = ProductVariant.unscoped_objects.get(sku="MF-12P")
        assert v.servings == 12
        assert v.tenant_id == tenant_a.id

    def test_sku_normalized_uppercase(
        self, client, owner_a, tenant_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/variants/",
            {
                "product": str(product_a.pk),
                "name": {"fr": "Test"},
                "sku": "  test-var  ",
                "price": "5.000",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert ProductVariant.unscoped_objects.filter(sku="TEST-VAR").exists()

    def test_create_duplicate_sku_fails(
        self, client, owner_a, tenant_a, product_a, variant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/variants/",
            {
                "product": str(product_a.pk),
                "name": {"fr": "Duplicate"},
                "sku": "mf-6p",  # → MF-6P → duplicate
                "price": "5.000",
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_cannot_use_product_from_other_tenant(
        self, client, owner_a, tenant_a, product_b
    ):
        """TenantScopedProductField → 400 invalid pk."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/variants/",
            {
                "product": str(product_b.pk),
                "name": {"fr": "Hack"},
                "sku": "HACK-1",
                "price": "5.000",
            },
            format="json",
        )
        assert resp.status_code == 400
        assert not ProductVariant.unscoped_objects.filter(sku="HACK-1").exists()

    def test_update_variant(
        self, client, owner_a, tenant_a, variant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"/api/v1/catalog/variants/{variant_a.pk}/",
            {"price": "13.500"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        variant_a.refresh_from_db()
        assert str(variant_a.price) == "13.500"

    def test_cannot_access_other_tenant_variant(
        self, client, owner_a, tenant_a, variant_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/catalog/variants/{variant_b.pk}/")
        assert resp.status_code == 404

    def test_default_variant_must_be_active(
        self, client, owner_a, tenant_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/variants/",
            {
                "product": str(product_a.pk),
                "name": {"fr": "Inactif"},
                "sku": "INACTIVE-1",
                "price": "5.000",
                "is_default": True,
                "is_active": False,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_set_default_action(
        self, client, owner_a, tenant_a, product_a, variant_a
    ):
        # Crée une 2ᵉ variante non-default
        with tenant_context(tenant_a.id):
            v2 = ProductVariant.objects.create(
                product=product_a,
                name={"fr": "12 parts"},
                sku="MF-12P",
                price="22.000",
                servings=12,
                is_default=False,
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/catalog/variants/{v2.pk}/set-default/"
        )
        assert resp.status_code == 200, resp.content

        v2.refresh_from_db()
        variant_a.refresh_from_db()
        assert v2.is_default is True
        assert variant_a.is_default is False

    def test_set_default_on_already_default_fails(
        self, client, owner_a, tenant_a, variant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/catalog/variants/{variant_a.pk}/set-default/"
        )
        assert resp.status_code == 400

    def test_cashier_cannot_create_variant(
        self, client, cashier_a, tenant_a, product_a
    ):
        """CASHIER n'a pas variants.create → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/variants/",
            {
                "product": str(product_a.pk),
                "name": {"fr": "Hack"},
                "sku": "HACK-2",
                "price": "5.000",
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/catalog/variants/")
        assert resp.status_code == 401