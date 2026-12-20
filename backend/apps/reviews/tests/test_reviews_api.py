"""Tests API avis clients — CRUD + modération + permissions."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.categories.models import Category
from apps.core.models import tenant_context
from apps.customers.models import Customer
from apps.permissions.models import Role, UserRole
from apps.products.models import Product
from apps.reviews.models import Review
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

# FIX: préfixe réel (apps/api/urls.py monte apps.reviews.urls sous `support/`)
REVIEWS_BASE = "/api/v1/support/reviews"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def tenant_a():
    return Tenant.objects.create(
        name="Tenant A", slug="tenant-a",
        email="a@x.tn", phone="+216 22 280 280",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def tenant_b():
    return Tenant.objects.create(
        name="Tenant B", slug="tenant-b",
        email="b@x.tn", phone="+216 55 280 280",
        status=Tenant.Status.ACTIVE, is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="LAC-1", name={"fr": "Lac 1"},
            phone="+216 22 280 281",
            governorate="tunis", city="Tunis",
            address_line="Rue du Lac",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="MNZ-1", name={"fr": "Menzah"},
            phone="+216 55 280 281",
            governorate="tunis", city="Tunis",
            address_line="Rue Menzah",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-rev@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 280 501",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-rev@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 280 502",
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
            name={"fr": "Autre"}, slug="autre",
        )


@pytest.fixture
def product_a(tenant_a, category_a):
    with tenant_context(tenant_a.id):
        return Product.objects.create(
            category=category_a,
            name={"fr": "Mille-feuille"},
            slug="mille-feuille",
            base_price="12.000", tax_rate="19.00",
        )


@pytest.fixture
def product_a2(tenant_a, category_a):
    with tenant_context(tenant_a.id):
        return Product.objects.create(
            category=category_a,
            name={"fr": "Éclair"},
            slug="eclair",
            base_price="6.000", tax_rate="19.00",
        )


@pytest.fixture
def product_b(tenant_b, category_b):
    with tenant_context(tenant_b.id):
        return Product.objects.create(
            category=category_b,
            name={"fr": "Baklava"},
            slug="baklava",
            base_price="8.000", tax_rate="19.00",
        )


@pytest.fixture
def customer_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Customer.objects.create(
            tenant_id=tenant_a.id,
            first_name="Alice",
            last_name="Martin",
            phone="+216 99 280 511",
            email="alice-rev@x.tn",
        )


@pytest.fixture
def customer_a2(tenant_a):
    with tenant_context(tenant_a.id):
        return Customer.objects.create(
            tenant_id=tenant_a.id,
            first_name="Bob",
            last_name="Bernard",
            phone="+216 99 280 512",
            email="bob-rev@x.tn",
        )


@pytest.fixture
def customer_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Customer.objects.create(
            tenant_id=tenant_b.id,
            first_name="Charlie",
            last_name="Durand",
            phone="+216 99 280 513",
            email="charlie-rev@x.tn",
        )


@pytest.fixture
def review_product_a(tenant_a, customer_a, product_a):
    with tenant_context(tenant_a.id):
        return Review.objects.create(
            tenant_id=tenant_a.id,
            customer=customer_a,
            product=product_a,
            rating=5,
            comment="Excellent gâteau !",
            is_approved=True,
        )


@pytest.fixture
def review_product_a2(tenant_a, customer_a2, product_a2):
    with tenant_context(tenant_a.id):
        return Review.objects.create(
            tenant_id=tenant_a.id,
            customer=customer_a2,
            product=product_a2,
            rating=3,
            comment="Moyen...",
            is_approved=False,
        )


@pytest.fixture
def review_b(tenant_b, customer_b, product_b):
    with tenant_context(tenant_b.id):
        return Review.objects.create(
            tenant_id=tenant_b.id,
            customer=customer_b,
            product=product_b,
            rating=4,
            comment="Pas mal",
            is_approved=True,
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
# Tests — Lecture
# ---------------------------------------------------------------------------
class TestReviewReadAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, review_product_a, review_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REVIEWS_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [r["id"] for r in resp.data["results"]]
        assert str(review_product_a.id) in ids
        assert str(review_b.id) not in ids

    def test_cannot_retrieve_other_tenant_review(
        self, client, owner_a, tenant_a, review_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REVIEWS_BASE}/{review_b.pk}/")
        assert resp.status_code == 404

    def test_filter_is_approved(
        self, client, owner_a, tenant_a,
        review_product_a, review_product_a2,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REVIEWS_BASE}/?is_approved=false")
        assert resp.status_code == 200, resp.content
        ids = [r["id"] for r in resp.data["results"]]
        assert str(review_product_a2.id) in ids
        assert str(review_product_a.id) not in ids

    def test_filter_by_rating(
        self, client, owner_a, tenant_a,
        review_product_a, review_product_a2,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REVIEWS_BASE}/?rating=5")
        assert resp.status_code == 200, resp.content
        ids = [r["id"] for r in resp.data["results"]]
        assert str(review_product_a.id) in ids
        assert str(review_product_a2.id) not in ids

    def test_filter_by_product(
        self, client, owner_a, tenant_a,
        review_product_a, product_a, review_product_a2,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REVIEWS_BASE}/?product={product_a.pk}")
        assert resp.status_code == 200, resp.content
        ids = [r["id"] for r in resp.data["results"]]
        assert str(review_product_a.id) in ids
        assert str(review_product_a2.id) not in ids


# ---------------------------------------------------------------------------
# Tests — Création
# ---------------------------------------------------------------------------
class TestReviewCreateAPI:

    def test_create_product_review(
        self, client, owner_a, tenant_a, customer_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/",
            {
                "customer": str(customer_a.pk),
                "product": str(product_a.pk),
                "rating": 5,
                "comment": "Superbe !",
                "is_approved": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["rating"] == 5
        assert resp.data["is_approved"] is True
        assert resp.data["replied_at"] is None

    def test_create_without_target_fails(
        self, client, owner_a, tenant_a, customer_a
    ):
        """Ni product ni order → 400 (review_has_target)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/",
            {
                "customer": str(customer_a.pk),
                "rating": 4,
                "comment": "Sans cible",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_rating_out_of_range_fails(
        self, client, owner_a, tenant_a, customer_a, product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/",
            {
                "customer": str(customer_a.pk),
                "product": str(product_a.pk),
                "rating": 6,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_verified_without_order_fails(
        self, client, owner_a, tenant_a, customer_a, product_a
    ):
        """is_verified_purchase=True sans order → 400."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/",
            {
                "customer": str(customer_a.pk),
                "product": str(product_a.pk),
                "rating": 5,
                "is_verified_purchase": True,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_cross_tenant_customer_fails(
        self, client, owner_a, tenant_a, product_a, customer_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/",
            {
                "customer": str(customer_b.pk),
                "product": str(product_a.pk),
                "rating": 5,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_cross_tenant_product_fails(
        self, client, owner_a, tenant_a, customer_a, product_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/",
            {
                "customer": str(customer_a.pk),
                "product": str(product_b.pk),
                "rating": 5,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_duplicate_review_fails(
        self, client, owner_a, tenant_a,
        review_product_a, customer_a, product_a,
    ):
        """Même (customer, product) qu'un avis existant → 400."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/",
            {
                "customer": str(customer_a.pk),
                "product": str(product_a.pk),
                "rating": 4,
                "comment": "Doublon",
            },
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests — Update / Delete
# ---------------------------------------------------------------------------
class TestReviewUpdateDeleteAPI:

    def test_update_is_approved(
        self, client, owner_a, tenant_a, review_product_a2
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{REVIEWS_BASE}/{review_product_a2.pk}/",
            {"is_approved": True},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        review_product_a2.refresh_from_db()
        assert review_product_a2.is_approved is True

    def test_update_reply_auto_sets_replied_at(
        self, client, owner_a, tenant_a, review_product_a
    ):
        """PATCH reply → replied_at auto-rempli par le serializer."""
        _auth(client, owner_a, tenant_a.slug)
        assert review_product_a.replied_at is None
        resp = client.patch(
            f"{REVIEWS_BASE}/{review_product_a.pk}/",
            {"reply": "Merci pour votre avis !"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        review_product_a.refresh_from_db()
        assert review_product_a.reply == "Merci pour votre avis !"
        assert review_product_a.replied_at is not None

    def test_clearing_reply_clears_replied_at(
        self, client, owner_a, tenant_a, review_product_a
    ):
        """PATCH reply="" → replied_at remis à None (cohérence DB)."""
        # Setup : d'abord mettre une réponse
        review_product_a.reply = "Initial"
        review_product_a.replied_at = review_product_a.created_at
        review_product_a.save()

        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{REVIEWS_BASE}/{review_product_a.pk}/",
            {"reply": ""},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        review_product_a.refresh_from_db()
        assert review_product_a.reply == ""
        assert review_product_a.replied_at is None

    def test_cannot_update_other_tenant_review(
        self, client, owner_a, tenant_a, review_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{REVIEWS_BASE}/{review_b.pk}/",
            {"is_approved": False},
            format="json",
        )
        assert resp.status_code == 404

    def test_delete_review(
        self, client, owner_a, tenant_a, review_product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"{REVIEWS_BASE}/{review_product_a.pk}/")
        assert resp.status_code == 204, resp.content
        assert not Review.unscoped_objects.filter(
            pk=review_product_a.pk
        ).exists()


# ---------------------------------------------------------------------------
# Tests — Actions (reply, approve, reject)
# ---------------------------------------------------------------------------
class TestReviewActionsAPI:

    def test_reply_action_sets_reply_and_replied_at(
        self, client, owner_a, tenant_a, review_product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/{review_product_a.pk}/reply/",
            {"reply": "Merci beaucoup !"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["reply"] == "Merci beaucoup !"
        assert resp.data["replied_at"] is not None
        review_product_a.refresh_from_db()
        assert review_product_a.reply == "Merci beaucoup !"
        assert review_product_a.replied_at is not None

    def test_reply_action_empty_fails(
        self, client, owner_a, tenant_a, review_product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/{review_product_a.pk}/reply/",
            {"reply": ""},
            format="json",
        )
        assert resp.status_code == 400

    def test_reply_action_other_tenant_404(
        self, client, owner_a, tenant_a, review_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/{review_b.pk}/reply/",
            {"reply": "Cross tenant"},
            format="json",
        )
        assert resp.status_code == 404

    def test_approve_action(
        self, client, owner_a, tenant_a, review_product_a2
    ):
        _auth(client, owner_a, tenant_a.slug)
        assert review_product_a2.is_approved is False
        resp = client.post(
            f"{REVIEWS_BASE}/{review_product_a2.pk}/approve/"
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["is_approved"] is True
        review_product_a2.refresh_from_db()
        assert review_product_a2.is_approved is True

    def test_reject_action(
        self, client, owner_a, tenant_a, review_product_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        assert review_product_a.is_approved is True
        resp = client.post(
            f"{REVIEWS_BASE}/{review_product_a.pk}/reject/"
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["is_approved"] is False
        review_product_a.refresh_from_db()
        assert review_product_a.is_approved is False


# ---------------------------------------------------------------------------
# Tests — Permissions
# ---------------------------------------------------------------------------
class TestReviewPermissions:

    def test_cashier_can_view_reviews(
        self, client, cashier_a, tenant_a, review_product_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{REVIEWS_BASE}/")
        assert resp.status_code == 200, resp.content

    def test_cashier_cannot_create_review(
        self, client, cashier_a, tenant_a, customer_a, product_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/",
            {
                "customer": str(customer_a.pk),
                "product": str(product_a.pk),
                "rating": 5,
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_cashier_cannot_reply(
        self, client, cashier_a, tenant_a, review_product_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{REVIEWS_BASE}/{review_product_a.pk}/reply/",
            {"reply": "Hack"},
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{REVIEWS_BASE}/")
        assert resp.status_code == 401