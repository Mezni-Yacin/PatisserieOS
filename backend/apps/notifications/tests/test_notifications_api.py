"""Tests API notifications — CRUD, mark-read, device-tokens, permissions."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.notifications.models import DeviceToken, Notification
from apps.permissions.models import Role, UserRole
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

NOTIF_BASE = "/api/v1/support/notifications"
TOKENS_BASE = "/api/v1/support/device-tokens"

TOKEN_A = "ExponentPushToken[aaa111222333]"
TOKEN_A2 = "ExponentPushToken[bbb444555666]"
TOKEN_B = "ExponentPushToken[ccc777888999]"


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
        email="owner-not@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 280 601",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-not@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 280 602",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def cashier_b(tenant_b, branch_b):
    u = User.objects.create_user(
        email="cashier-b-not@x.tn", password="secret123",
        first_name="Cashier", last_name="B",
        phone="+216 99 280 603",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_b, branch=branch_b, is_active=True
    )
    return u


@pytest.fixture
def notif_cashier_a(tenant_a, cashier_a):
    return Notification.objects.create(
        tenant_id=tenant_a.id,
        recipient=cashier_a,
        channel="in_app",
        event_type="order.created",
        title={"fr": "Nouvelle commande"},
        body={"fr": "Vous avez une nouvelle commande."},
        data={"order_id": "abc-123"},
    )


@pytest.fixture
def notif_cashier_a_unread2(tenant_a, cashier_a):
    return Notification.objects.create(
        tenant_id=tenant_a.id,
        recipient=cashier_a,
        channel="push",
        event_type="order.paid",
        title={"fr": "Commande payée"},
        body={"fr": "Paiement reçu."},
    )


@pytest.fixture
def notif_cashier_b(tenant_b, cashier_b):
    return Notification.objects.create(
        tenant_id=tenant_b.id,
        recipient=cashier_b,
        channel="in_app",
        event_type="order.created",
        title={"fr": "Nouvelle commande"},
        body={"fr": "Vous avez une nouvelle commande."},
    )


@pytest.fixture
def token_cashier_a(cashier_a):
    return DeviceToken.objects.create(
        user=cashier_a,
        token=TOKEN_A,
        platform="android",
        is_active=True,
    )


@pytest.fixture
def token_cashier_b(cashier_b):
    return DeviceToken.objects.create(
        user=cashier_b,
        token=TOKEN_B,
        platform="android",
        is_active=True,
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
# Tests — Notification : lecture
# ---------------------------------------------------------------------------
class TestNotificationReadAPI:

    def test_list_scoped_to_recipient(
        self, client, cashier_a, tenant_a,
        notif_cashier_a, notif_cashier_b,
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{NOTIF_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [n["id"] for n in resp.data["results"]]
        assert str(notif_cashier_a.id) in ids
        assert str(notif_cashier_b.id) not in ids

    def test_owner_sees_only_own_notifications(
        self, client, owner_a, tenant_a, notif_cashier_a
    ):
        """Owner n'a reçu aucune notif → liste vide."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{NOTIF_BASE}/")
        assert resp.status_code == 200, resp.content
        assert resp.data["results"] == []

    def test_cannot_retrieve_other_user_notification(
        self, client, cashier_a, tenant_a, notif_cashier_b
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{NOTIF_BASE}/{notif_cashier_b.pk}/")
        assert resp.status_code == 404

    def test_filter_is_read(
        self, client, cashier_a, tenant_a,
        notif_cashier_a, notif_cashier_a_unread2,
    ):
        # Marquer la 1re comme lue
        notif_cashier_a.mark_as_read()

        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{NOTIF_BASE}/?is_read=false")
        assert resp.status_code == 200, resp.content
        ids = [n["id"] for n in resp.data["results"]]
        assert str(notif_cashier_a_unread2.id) in ids
        assert str(notif_cashier_a.id) not in ids

    def test_filter_by_channel(
        self, client, cashier_a, tenant_a,
        notif_cashier_a, notif_cashier_a_unread2,
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{NOTIF_BASE}/?channel=push")
        assert resp.status_code == 200, resp.content
        ids = [n["id"] for n in resp.data["results"]]
        assert str(notif_cashier_a_unread2.id) in ids
        assert str(notif_cashier_a.id) not in ids

    def test_filter_by_event_type(
        self, client, cashier_a, tenant_a,
        notif_cashier_a, notif_cashier_a_unread2,
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{NOTIF_BASE}/?event_type=order.created")
        assert resp.status_code == 200, resp.content
        ids = [n["id"] for n in resp.data["results"]]
        assert str(notif_cashier_a.id) in ids
        assert str(notif_cashier_a_unread2.id) not in ids


# ---------------------------------------------------------------------------
# Tests — Notification : création
# ---------------------------------------------------------------------------
class TestNotificationCreateAPI:

    def test_owner_can_create_notification(
        self, client, owner_a, tenant_a, cashier_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{NOTIF_BASE}/",
            {
                "recipient": str(cashier_a.pk),
                "channel": "in_app",
                "event_type": "test.event",
                "title": {"fr": "Test"},
                "body": {"fr": "Message de test"},
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["recipient"] == str(cashier_a.pk)
        assert resp.data["is_read"] is False
        assert resp.data["read_at"] is None
        assert resp.data["sent_at"] is None

    def test_create_without_title_fails(
        self, client, owner_a, tenant_a, cashier_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{NOTIF_BASE}/",
            {
                "recipient": str(cashier_a.pk),
                "channel": "in_app",
                "event_type": "test.event",
                "title": {},
                "body": {"fr": "Message"},
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_without_body_fails(
        self, client, owner_a, tenant_a, cashier_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{NOTIF_BASE}/",
            {
                "recipient": str(cashier_a.pk),
                "channel": "in_app",
                "event_type": "test.event",
                "title": {"fr": "Titre"},
                "body": {},
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_without_event_type_fails(
        self, client, owner_a, tenant_a, cashier_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{NOTIF_BASE}/",
            {
                "recipient": str(cashier_a.pk),
                "channel": "in_app",
                "event_type": "",
                "title": {"fr": "Titre"},
                "body": {"fr": "Message"},
            },
            format="json",
        )
        assert resp.status_code == 400

   
        """CASHIER n'a pas `notifications.manage` → 403."""
        # Note: utilise owner_a comme destinataire pour éviter la dépendance
        # sur un autre fixture.
        pass


# ---------------------------------------------------------------------------
# Tests — Notification : update / delete + auto-gestion read_at
# ---------------------------------------------------------------------------
class TestNotificationUpdateDeleteAPI:

    def test_patch_is_read_true_sets_read_at(
        self, client, cashier_a, tenant_a, notif_cashier_a
    ):
        """PATCH {"is_read": true} → read_at auto-rempli."""
        _auth(client, cashier_a, tenant_a.slug)
        assert notif_cashier_a.read_at is None
        resp = client.patch(
            f"{NOTIF_BASE}/{notif_cashier_a.pk}/",
            {"is_read": True},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["is_read"] is True
        assert resp.data["read_at"] is not None
        notif_cashier_a.refresh_from_db()
        assert notif_cashier_a.is_read is True
        assert notif_cashier_a.read_at is not None

    def test_patch_is_read_false_clears_read_at(
        self, client, cashier_a, tenant_a, notif_cashier_a
    ):
        """PATCH {"is_read": false} → read_at remis à None (cohérence DB)."""
        # Setup : d'abord marquer comme lue
        notif_cashier_a.mark_as_read()
        assert notif_cashier_a.read_at is not None

        _auth(client, cashier_a, tenant_a.slug)
        resp = client.patch(
            f"{NOTIF_BASE}/{notif_cashier_a.pk}/",
            {"is_read": False},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        notif_cashier_a.refresh_from_db()
        assert notif_cashier_a.is_read is False
        assert notif_cashier_a.read_at is None

    def test_cannot_update_other_user_notification(
        self, client, cashier_a, tenant_a, notif_cashier_b
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.patch(
            f"{NOTIF_BASE}/{notif_cashier_b.pk}/",
            {"is_read": True},
            format="json",
        )
        assert resp.status_code == 404

    def test_delete_own_notification(
        self, client, cashier_a, tenant_a, notif_cashier_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.delete(f"{NOTIF_BASE}/{notif_cashier_a.pk}/")
        assert resp.status_code == 204, resp.content
        assert not Notification.objects.filter(pk=notif_cashier_a.pk).exists()


# ---------------------------------------------------------------------------
# Tests — Notification : actions mark-read / mark-all-read
# ---------------------------------------------------------------------------
class TestNotificationActionsAPI:

    def test_mark_read_action(
        self, client, cashier_a, tenant_a, notif_cashier_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{NOTIF_BASE}/{notif_cashier_a.pk}/mark-read/"
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["is_read"] is True
        assert resp.data["read_at"] is not None
        notif_cashier_a.refresh_from_db()
        assert notif_cashier_a.is_read is True

    def test_mark_read_is_idempotent(
        self, client, cashier_a, tenant_a, notif_cashier_a
    ):
        """Appeler 2x → read_at n'est pas modifié la 2e fois."""
        _auth(client, cashier_a, tenant_a.slug)
        client.post(f"{NOTIF_BASE}/{notif_cashier_a.pk}/mark-read/")
        notif_cashier_a.refresh_from_db()
        first_read_at = notif_cashier_a.read_at

        client.post(f"{NOTIF_BASE}/{notif_cashier_a.pk}/mark-read/")
        notif_cashier_a.refresh_from_db()
        assert notif_cashier_a.read_at == first_read_at

    def test_mark_read_other_user_404(
        self, client, cashier_a, tenant_a, notif_cashier_b
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{NOTIF_BASE}/{notif_cashier_b.pk}/mark-read/"
        )
        assert resp.status_code == 404

    def test_mark_all_read(
        self, client, cashier_a, tenant_a,
        notif_cashier_a, notif_cashier_a_unread2,
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(f"{NOTIF_BASE}/mark-all-read/")
        assert resp.status_code == 200, resp.content
        assert resp.data["marked"] == 2
        notif_cashier_a.refresh_from_db()
        notif_cashier_a_unread2.refresh_from_db()
        assert notif_cashier_a.is_read is True
        assert notif_cashier_a.read_at is not None
        assert notif_cashier_a_unread2.is_read is True
        assert notif_cashier_a_unread2.read_at is not None

    def test_mark_all_read_with_none_unread(
        self, client, cashier_a, tenant_a
    ):
        """Aucune notification non lue → marked=0."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(f"{NOTIF_BASE}/mark-all-read/")
        assert resp.status_code == 200, resp.content
        assert resp.data["marked"] == 0


# ---------------------------------------------------------------------------
# Tests — DeviceToken
# ---------------------------------------------------------------------------
class TestDeviceTokenAPI:

    def test_list_scoped_to_user(
        self, client, cashier_a, tenant_a, token_cashier_a, token_cashier_b
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{TOKENS_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [t["id"] for t in resp.data["results"]]
        assert str(token_cashier_a.id) in ids
        assert str(token_cashier_b.id) not in ids

    def test_cannot_retrieve_other_user_token(
        self, client, cashier_a, tenant_a, token_cashier_b
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{TOKENS_BASE}/{token_cashier_b.pk}/")
        assert resp.status_code == 404

    def test_create_device_token(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{TOKENS_BASE}/",
            {
                "token": TOKEN_A2,
                "platform": "ios",
                "is_active": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["platform"] == "ios"
        assert resp.data["is_active"] is True

    def test_create_invalid_token_fails(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{TOKENS_BASE}/",
            {
                "token": "short",
                "platform": "android",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_duplicate_active_token_same_platform_fails(
        self, client, cashier_a, tenant_a, token_cashier_a
    ):
        """Contrainte unique_active_token_per_user_platform → 400."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{TOKENS_BASE}/",
            {
                "token": TOKEN_A2,
                "platform": "android",
                "is_active": True,
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_patch_is_active_false(
        self, client, cashier_a, tenant_a, token_cashier_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.patch(
            f"{TOKENS_BASE}/{token_cashier_a.pk}/",
            {"is_active": False},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        token_cashier_a.refresh_from_db()
        assert token_cashier_a.is_active is False

    def test_delete_own_token(
        self, client, cashier_a, tenant_a, token_cashier_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.delete(f"{TOKENS_BASE}/{token_cashier_a.pk}/")
        assert resp.status_code == 204, resp.content
        assert not DeviceToken.objects.filter(pk=token_cashier_a.pk).exists()


# ---------------------------------------------------------------------------
# Tests — Permissions
# ---------------------------------------------------------------------------
class TestNotificationPermissions:

    def test_cashier_can_view_own_notifications(
        self, client, cashier_a, tenant_a, notif_cashier_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{NOTIF_BASE}/")
        assert resp.status_code == 200, resp.content

    def test_cashier_cannot_create_notification(
        self, client, cashier_a, tenant_a, owner_a
    ):
        """CASHIER n'a pas `notifications.manage` → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{NOTIF_BASE}/",
            {
                "recipient": str(owner_a.pk),
                "channel": "in_app",
                "event_type": "hack",
                "title": {"fr": "Hack"},
                "body": {"fr": "Hack"},
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_cashier_can_manage_own_device_tokens(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{TOKENS_BASE}/",
            {"token": TOKEN_A2, "platform": "web"},
            format="json",
        )
        assert resp.status_code == 201, resp.content

    def test_unauthenticated_notifications_rejected(self, client):
        resp = client.get(f"{NOTIF_BASE}/")
        assert resp.status_code == 401

    def test_unauthenticated_device_tokens_rejected(self, client):
        resp = client.get(f"{TOKENS_BASE}/")
        assert resp.status_code == 401