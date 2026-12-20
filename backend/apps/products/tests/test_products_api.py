"""Tests API products — CRUD + isolation + images + availabilities."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.products.models import BranchProductAvailability, Product, ProductImage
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
        phone="+216 22 140 140",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 140 140",
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1",
            name={"fr": "Lac 1"},
            phone="+216 22 140 141",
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
            phone="+216 55 140 141",
            governorate="tunis",
            city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-prod@x.tn",
        password="secret123",
        first_name="Owner",
        last_name="A",
        phone="+216 99 140 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-prod@x.tn",
        password="secret123",
        first_name="Cashier",
        last_name="A",
        phone="+216 99 140 002",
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
            name={"fr": "Gâteaux"},
            slug="gateaux",
        )


@pytest.fixture
def category_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Category.objects.create(
            name={"fr": "Pâtisseries"},
            slug="patisseries",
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
            is_available_online=True,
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
# Tests — Product
# ---------------------------------------------------------------------------
class TestProductAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, product_a, product_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/catalog/products/")
        assert resp.status_code == 200, resp.content
        slugs = [p["slug"] for p in resp.data["results"]]
        assert "mille-feuille" in slugs
        assert "baklava" not in slugs

    def test_create_product(
        self, client, owner_a, tenant_a, category_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/products/",
            {
                "category": str(category_a.pk),
                "name": {"fr": "Éclair au chocolat"},
                "slug": "eclair-chocolat",
                "sku": "eclair-choc-1",  # lowercase → normalisé
                "base_price": "4.500",
                "tax_rate": "19.00",
                "preparation_time_minutes": 20,
                "allergens": ["gluten", "lactose"],
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # SKU normalisé
        prod = Product.unscoped_objects.get(slug="eclair-chocolat")
        assert prod.sku == "ECLAIR-CHOC-1"
        assert prod.allergens == ["gluten", "lactose"]

    def test_create_duplicate_slug_fails(
        self, client, owner_a, tenant_a, product_a, category_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/products/",
            {
                "category": str(category_a.pk),
                "name": {"fr": "Duplicate"},
                "slug": "mille-feuille",  # déjà pris
                "base_price": "10.000",
            },
            format="json",
        )
        assert resp.status_code in (400, 409), resp.content

    def test_cannot_use_category_from_other_tenant(
        self, client, owner_a, tenant_a, category_b
    ):
        """TenantScopedCategoryField → 400 invalid pk."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/products/",
            {
                "category": str(category_b.pk),  # autre tenant
                "name": {"fr": "Hack"},
                "slug": "hack",
                "base_price": "10.000",
            },
            format="json",
        )
        assert resp.status_code == 400
        assert not Product.unscoped_objects.filter(slug="hack").exists()

    def test_custom_cake_requires_customizable(
        self, client, owner_a, tenant_a, category_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/products/",
            {
                "category": str(category_a.pk),
                "name": {"fr": "Gâteau perso"},
                "slug": "gateau-perso",
                "product_type": "custom_cake",
                "is_customizable": False,  # incohérent
                "base_price": "50.000",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_cannot_access_other_tenant_product(
        self, client, owner_a, tenant_a, product_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"/api/v1/catalog/products/{product_b.pk}/")
        assert resp.status_code == 404

    def test_publish_product(self, client, owner_a, tenant_a, product_a):
        Product.unscoped_objects.filter(pk=product_a.pk).update(
            is_available_online=False
        )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/catalog/products/{product_a.pk}/publish/"
        )
        assert resp.status_code == 200, resp.content
        product_a.refresh_from_db()
        assert product_a.is_available_online is True

    def test_cashier_cannot_publish(
        self, client, cashier_a, tenant_a, product_a
    ):
        """CASHIER n'a pas products.publish → 403."""
        Product.unscoped_objects.filter(pk=product_a.pk).update(
            is_available_online=False
        )

        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/catalog/products/{product_a.pk}/publish/"
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Tests — ProductImage
# ---------------------------------------------------------------------------
class TestProductImageAPI:

    def test_list_images_of_product(
        self, client, owner_a, tenant_a, product_a
    ):
        with tenant_context(tenant_a.id):
            ProductImage.objects.create(
                product=product_a,
                image="products/test.jpg",
                is_primary=True,
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"/api/v1/catalog/products/{product_a.pk}/images/"
        )
        assert resp.status_code == 200
        assert len(resp.data) == 1

    def test_list_images_standalone_scoped(
        self, client, owner_a, tenant_a, product_a,
        tenant_b, product_b,
    ):
        with tenant_context(tenant_a.id):
            ProductImage.objects.create(
                product=product_a, image="a.jpg"
            )
        with tenant_context(tenant_b.id):
            ProductImage.objects.create(
                product=product_b, image="b.jpg"
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/catalog/product-images/")
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 1


# ---------------------------------------------------------------------------
# Tests — BranchProductAvailability
# ---------------------------------------------------------------------------
class TestAvailabilityAPI:

    def test_create_availability(
        self, client, owner_a, tenant_a, branch_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/availabilities/",
            {
                "branch": str(branch_a.pk),
                "product": str(product_a.pk),
                "is_available": True,
                "price_override": "13.500",
                "daily_stock_limit": 20,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert BranchProductAvailability.unscoped_objects.filter(
            branch=branch_a, product=product_a
        ).exists()

    def test_cannot_create_for_other_tenant_branch(
        self, client, owner_a, tenant_a, branch_b, product_a
    ):
        """branch_b est d'un autre tenant → 400 invalid pk."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/availabilities/",
            {
                "branch": str(branch_b.pk),
                "product": str(product_a.pk),
                "is_available": True,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_unavailable_with_stock_limit_rejected(
        self, client, owner_a, tenant_a, branch_a, product_a
    ):
        """is_available=False + daily_stock_limit≠None → 400."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/availabilities/",
            {
                "branch": str(branch_a.pk),
                "product": str(product_a.pk),
                "is_available": False,
                "daily_stock_limit": 10,  # incohérent
            },
            format="json",
        )
        assert resp.status_code == 400