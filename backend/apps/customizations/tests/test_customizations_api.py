"""Tests API customizations — CRUD + isolation + cohérence."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.customizations.models import (
    Customization,
    CustomizationOption,
    ProductCustomization,
)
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
        name="Tenant A", slug="tenant-a",
        email="a@x.tn", phone="+216 22 160 160",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B", slug="tenant-b",
        email="b@x.tn", phone="+216 55 160 160",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 160 161",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-cust@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 160 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-cust2@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 160 002",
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
            category=category_a, name={"fr": "Mille-feuille"},
            slug="mille-feuille", base_price="12.500", tax_rate="19.00",
        )


@pytest.fixture
def product_b(tenant_b, category_b):
    with tenant_context(tenant_b.id):
        return Product.objects.create(
            category=category_b, name={"fr": "Baklava"},
            slug="baklava", base_price="8.000", tax_rate="19.00",
        )


@pytest.fixture
def customization_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Customization.objects.create(
            name={"fr": "Parfum génoise"},
            input_type="single_choice",
            max_selections=1,
        )


@pytest.fixture
def customization_text_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Customization.objects.create(
            name={"fr": "Texte personnalisé"},
            input_type="text",
            max_selections=1,
        )


@pytest.fixture
def customization_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Customization.objects.create(
            name={"fr": "Saveur"},
            input_type="single_choice",
            max_selections=1,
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
# Tests Customization
# ---------------------------------------------------------------------------
class TestCustomizationAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, customization_a, customization_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/catalog/customizations/")
        assert resp.status_code == 200, resp.content
        names = [c["name"]["fr"] for c in resp.data["results"]]
        assert "Parfum génoise" in names
        assert "Saveur" not in names

    def test_create_customization(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/customizations/",
            {
                "name": {"fr": "Glaçage", "ar": "تزيين"},
                "input_type": "single_choice",
                "max_selections": 1,
                "sort_order": 2,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert Customization.unscoped_objects.filter(
            name__fr="Glaçage", tenant=tenant_a
        ).exists()

    def test_single_choice_invalid_max_selections(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/customizations/",
            {
                "name": {"fr": "Incohérent"},
                "input_type": "single_choice",
                "max_selections": 3,  # ❌ doit être 1
            },
            format="json",
        )
        assert resp.status_code == 400
        assert "max_selections" in resp.data

    def test_text_group_invalid_max_selections(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/customizations/",
            {
                "name": {"fr": "Texte"},
                "input_type": "text",
                "max_selections": 3,  # ❌ doit être 1
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_cannot_access_other_tenant_customization(
        self, client, owner_a, tenant_a, customization_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"/api/v1/catalog/customizations/{customization_b.pk}/"
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests CustomizationOption
# ---------------------------------------------------------------------------
class TestCustomizationOptionAPI:

    def test_create_option(self, client, owner_a, tenant_a, customization_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/customization-options/",
            {
                "customization": str(customization_a.pk),
                "name": {"fr": "Vanille"},
                "extra_price": "2.500",
                "is_default": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert CustomizationOption.unscoped_objects.filter(
            name__fr="Vanille", customization=customization_a
        ).exists()

    def test_create_duplicate_default_fails(
        self, client, owner_a, tenant_a, customization_a
    ):
        with tenant_context(tenant_a.id):
            CustomizationOption.objects.create(
                customization=customization_a,
                name={"fr": "Chocolat"},
                is_default=True,
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/customization-options/",
            {
                "customization": str(customization_a.pk),
                "name": {"fr": "Vanille"},
                "is_default": True,  # ❌ déjà une default
            },
            format="json",
        )
        assert resp.status_code in (400, 409)

    def test_create_option_on_text_group_fails(
        self, client, owner_a, tenant_a, customization_text_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/customization-options/",
            {
                "customization": str(customization_text_a.pk),
                "name": {"fr": "Option texte"},
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_cannot_use_customization_from_other_tenant(
        self, client, owner_a, tenant_a, customization_b
    ):
        """TenantScopedCustomizationField → 400 invalid pk."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/customization-options/",
            {
                "customization": str(customization_b.pk),
                "name": {"fr": "Hack"},
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_set_default_action(
        self, client, owner_a, tenant_a, customization_a
    ):
        with tenant_context(tenant_a.id):
            CustomizationOption.objects.create(
                customization=customization_a,
                name={"fr": "Chocolat"}, is_default=True,
            )
            vanilla = CustomizationOption.objects.create(
                customization=customization_a,
                name={"fr": "Vanille"}, is_default=False,
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"/api/v1/catalog/customization-options/{vanilla.pk}/set-default/"
        )
        assert resp.status_code == 200, resp.content
        vanilla.refresh_from_db()
        assert vanilla.is_default is True

        # L'ancienne n'est plus default
        old = CustomizationOption.unscoped_objects.get(name__fr="Chocolat")
        assert old.is_default is False


# ---------------------------------------------------------------------------
# Tests ProductCustomization
# ---------------------------------------------------------------------------
class TestProductCustomizationAPI:

    def test_create_link(
        self, client, owner_a, tenant_a, product_a, customization_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/product-customizations/",
            {
                "product": str(product_a.pk),
                "customization": str(customization_a.pk),
                "sort_order": 1,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert ProductCustomization.unscoped_objects.filter(
            product=product_a, customization=customization_a
        ).exists()

    def test_cannot_link_cross_tenant(
        self, client, owner_a, tenant_a, product_a, customization_b
    ):
        """Le customization d'un autre tenant → 400 invalid pk."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/product-customizations/",
            {
                "product": str(product_a.pk),
                "customization": str(customization_b.pk),
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_duplicate_link_fails(
        self, client, owner_a, tenant_a, product_a, customization_a
    ):
        with tenant_context(tenant_a.id):
            ProductCustomization.objects.create(
                product=product_a, customization=customization_a,
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            "/api/v1/catalog/product-customizations/",
            {
                "product": str(product_a.pk),
                "customization": str(customization_a.pk),
            },
            format="json",
        )
        assert resp.status_code in (400, 409)

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, product_a, customization_a
    ):
        with tenant_context(tenant_a.id):
            ProductCustomization.objects.create(
                product=product_a, customization=customization_a,
            )

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get("/api/v1/catalog/product-customizations/")
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 1


# ---------------------------------------------------------------------------
# Tests permissions
# ---------------------------------------------------------------------------
class TestPermissions:

    def test_cashier_cannot_view_customizations(
        self, client, cashier_a, tenant_a
    ):
        """CASHIER n'a pas customizations.* → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get("/api/v1/catalog/customizations/")
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get("/api/v1/catalog/customizations/")
        assert resp.status_code == 401