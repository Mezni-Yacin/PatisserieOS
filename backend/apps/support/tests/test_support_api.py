"""Tests API support — SupportTicket + TicketMessage."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.support.models import SupportTicket, TicketMessage
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

TICKETS_BASE = "/api/v1/support/tickets"
MESSAGES_BASE = "/api/v1/support/ticket-messages"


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
            code="BIZ-1", name={"fr": "Bizerte"},
            phone="+216 55 280 281",
            governorate="bizerte", city="Bizerte",
            address_line="Rue de la Plage",
        )


@pytest.fixture
def owner_a(tenant_a):
    u = User.objects.create_user(
        email="owner-sup@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 281 001",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-sup@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 281 002",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def owner_b(tenant_b):
    u = User.objects.create_user(
        email="owner-b-sup@x.tn", password="secret123",
        first_name="Owner", last_name="B",
        phone="+216 99 281 003",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_b, is_active=True)
    return u


@pytest.fixture
def ticket_a(tenant_a, branch_a, owner_a):
    return SupportTicket.objects.create(
        tenant=tenant_a,
        branch=branch_a,
        created_by=owner_a,
        subject="Problème d'impression",
        category="technical",
        priority="high",
        status="open",
    )


@pytest.fixture
def ticket_a_in_progress(tenant_a, branch_a, owner_a):
    return SupportTicket.objects.create(
        tenant=tenant_a,
        branch=branch_a,
        created_by=owner_a,
        subject="Bug paiement",
        category="technical",
        priority="urgent",
        status="in_progress",
    )


@pytest.fixture
def ticket_b(tenant_b, branch_b, owner_b):
    return SupportTicket.objects.create(
        tenant=tenant_b,
        branch=branch_b,
        created_by=owner_b,
        subject="Question facturation",
        category="billing",
        priority="medium",
        status="open",
    )


@pytest.fixture
def message_a(tenant_a, ticket_a, owner_a):
    return TicketMessage.objects.create(
        ticket=ticket_a,
        sender=owner_a,
        body="Bonjour, impossible d'imprimer les tickets.",
    )


@pytest.fixture
def message_b(tenant_b, ticket_b, owner_b):
    return TicketMessage.objects.create(
        ticket=ticket_b,
        sender=owner_b,
        body="Message d'un autre tenant.",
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
# Tests — SupportTicket : lecture
# ---------------------------------------------------------------------------
class TestSupportTicketReadAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, ticket_a, ticket_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{TICKETS_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [t["id"] for t in resp.data["results"]]
        assert str(ticket_a.id) in ids
        assert str(ticket_b.id) not in ids

    def test_cannot_retrieve_other_tenant_ticket(
        self, client, owner_a, tenant_a, ticket_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{TICKETS_BASE}/{ticket_b.pk}/")
        assert resp.status_code == 404

    def test_filter_by_status(
        self, client, owner_a, tenant_a, ticket_a, ticket_a_in_progress
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{TICKETS_BASE}/?status=in_progress")
        assert resp.status_code == 200, resp.content
        ids = [t["id"] for t in resp.data["results"]]
        assert str(ticket_a_in_progress.id) in ids
        assert str(ticket_a.id) not in ids

    def test_filter_by_priority(
        self, client, owner_a, tenant_a, ticket_a, ticket_a_in_progress
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{TICKETS_BASE}/?priority=urgent")
        assert resp.status_code == 200, resp.content
        ids = [t["id"] for t in resp.data["results"]]
        assert str(ticket_a_in_progress.id) in ids
        assert str(ticket_a.id) not in ids


# ---------------------------------------------------------------------------
# Tests — SupportTicket : création
# ---------------------------------------------------------------------------
class TestSupportTicketCreateAPI:

    def test_create_ticket(
        self, client, owner_a, tenant_a, branch_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{TICKETS_BASE}/",
            {
                "subject": "Impossible de me connecter",
                "category": "technical",
                "priority": "high",
                "branch": str(branch_a.pk),
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        # ticket_number auto-généré
        assert resp.data["ticket_number"].startswith("TKT-")
        # created_by = owner_a
        assert resp.data["created_by"] == str(owner_a.pk)
        # status par défaut = open
        assert resp.data["status"] == "open"
        assert resp.data["is_open"] is True

    def test_create_ticket_without_subject_fails(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{TICKETS_BASE}/",
            {
                "subject": "",
                "category": "technical",
                "priority": "low",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_ticket_forces_status_to_open_by_default(
        self, client, owner_a, tenant_a
    ):
        """Sans status dans le payload → OPEN (valeur du modèle)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{TICKETS_BASE}/",
            {
                "subject": "Test default status",
                "category": "feature",
                "priority": "low",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["status"] == "open"

    def test_create_ticket_with_cross_tenant_branch_fails(
        self, client, owner_a, tenant_a, branch_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{TICKETS_BASE}/",
            {
                "subject": "Cross branch",
                "category": "technical",
                "priority": "low",
                "branch": str(branch_b.pk),
            },
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests — SupportTicket : transitions de statut (auto-gestion timestamps)
# ---------------------------------------------------------------------------
class TestSupportTicketStatusAPI:

    def test_patch_to_in_progress_keeps_timestamps_null(
        self, client, owner_a, tenant_a, ticket_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{TICKETS_BASE}/{ticket_a.pk}/",
            {"status": "in_progress"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "in_progress"
        assert resp.data["resolved_at"] is None
        assert resp.data["closed_at"] is None

    def test_patch_to_resolved_sets_resolved_at(
        self, client, owner_a, tenant_a, ticket_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        assert ticket_a.resolved_at is None
        resp = client.patch(
            f"{TICKETS_BASE}/{ticket_a.pk}/",
            {"status": "resolved"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "resolved"
        assert resp.data["resolved_at"] is not None
        assert resp.data["closed_at"] is None
        ticket_a.refresh_from_db()
        assert ticket_a.resolved_at is not None

    def test_patch_to_closed_sets_closed_and_resolved_at(
        self, client, owner_a, tenant_a, ticket_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{TICKETS_BASE}/{ticket_a.pk}/",
            {"status": "closed"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "closed"
        assert resp.data["resolved_at"] is not None
        assert resp.data["closed_at"] is not None

    def test_patch_reopen_resets_timestamps(
        self, client, owner_a, tenant_a, ticket_a
    ):
        """Passer de closed à open → reset resolved_at + closed_at."""
        # 1) Fermer le ticket
        _auth(client, owner_a, tenant_a.slug)
        client.patch(
            f"{TICKETS_BASE}/{ticket_a.pk}/",
            {"status": "closed"},
            format="json",
        )
        ticket_a.refresh_from_db()
        assert ticket_a.resolved_at is not None
        assert ticket_a.closed_at is not None

        # 2) Réouvrir
        resp = client.patch(
            f"{TICKETS_BASE}/{ticket_a.pk}/",
            {"status": "open"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        ticket_a.refresh_from_db()
        assert ticket_a.resolved_at is None
        assert ticket_a.closed_at is None


# ---------------------------------------------------------------------------
# Tests — SupportTicket : update / delete / assign
# ---------------------------------------------------------------------------
class TestSupportTicketUpdateDeleteAPI:

    def test_assign_ticket(
        self, client, owner_a, tenant_a, ticket_a, cashier_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{TICKETS_BASE}/{ticket_a.pk}/",
            {"assigned_to": str(cashier_a.pk)},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["assigned_to"] == str(cashier_a.pk)
        ticket_a.refresh_from_db()
        assert ticket_a.assigned_to_id == cashier_a.pk

    def test_cannot_update_other_tenant_ticket(
        self, client, owner_a, tenant_a, ticket_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{TICKETS_BASE}/{ticket_b.pk}/",
            {"priority": "low"},
            format="json",
        )
        assert resp.status_code == 404

    def test_delete_ticket(
        self, client, owner_a, tenant_a, ticket_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"{TICKETS_BASE}/{ticket_a.pk}/")
        assert resp.status_code == 204, resp.content
        assert not SupportTicket.objects.filter(pk=ticket_a.pk).exists()


# ---------------------------------------------------------------------------
# Tests — TicketMessage : lecture
# ---------------------------------------------------------------------------
class TestTicketMessageReadAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, message_a, message_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{MESSAGES_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [m["id"] for m in resp.data["results"]]
        assert str(message_a.id) in ids
        assert str(message_b.id) not in ids

    def test_filter_by_ticket(
        self, client, owner_a, tenant_a, ticket_a, message_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{MESSAGES_BASE}/?ticket={ticket_a.pk}")
        assert resp.status_code == 200, resp.content
        ids = [m["id"] for m in resp.data["results"]]
        assert str(message_a.id) in ids

    def test_cannot_retrieve_other_tenant_message(
        self, client, owner_a, tenant_a, message_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{MESSAGES_BASE}/{message_b.pk}/")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — TicketMessage : création
# ---------------------------------------------------------------------------
class TestTicketMessageCreateAPI:

    def test_create_message(
        self, client, owner_a, tenant_a, ticket_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{MESSAGES_BASE}/",
            {
                "ticket": str(ticket_a.pk),
                "body": "Voici plus de détails sur le bug.",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["sender"] == str(owner_a.pk)
        assert resp.data["is_internal_note"] is False

    def test_create_internal_note(
        self, client, owner_a, tenant_a, ticket_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{MESSAGES_BASE}/",
            {
                "ticket": str(ticket_a.pk),
                "body": "Note interne pour l'équipe support.",
                "is_internal_note": True,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["is_internal_note"] is True

    def test_create_message_with_empty_body_fails(
        self, client, owner_a, tenant_a, ticket_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{MESSAGES_BASE}/",
            {
                "ticket": str(ticket_a.pk),
                "body": "   ",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_message_on_other_tenant_ticket_fails(
        self, client, owner_a, tenant_a, ticket_b
    ):
        """Ticket d'un autre tenant → 400 (invalid pk)."""
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{MESSAGES_BASE}/",
            {
                "ticket": str(ticket_b.pk),
                "body": "Cross tenant attempt",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_message_updates_ticket_last_message_at(
        self, client, owner_a, tenant_a, ticket_a
    ):
        """Un nouveau message met à jour `ticket.last_message_at`."""
        _auth(client, owner_a, tenant_a.slug)
        assert ticket_a.last_message_at is None
        client.post(
            f"{MESSAGES_BASE}/",
            {
                "ticket": str(ticket_a.pk),
                "body": "Premier message.",
            },
            format="json",
        )
        ticket_a.refresh_from_db()
        assert ticket_a.last_message_at is not None


# ---------------------------------------------------------------------------
# Tests — TicketMessage : update / delete
# ---------------------------------------------------------------------------
class TestTicketMessageUpdateDeleteAPI:

    def test_cannot_update_other_tenant_message(
        self, client, owner_a, tenant_a, message_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{MESSAGES_BASE}/{message_b.pk}/",
            {"body": "Hack"},
            format="json",
        )
        assert resp.status_code == 404

    def test_delete_own_message(
        self, client, owner_a, tenant_a, message_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"{MESSAGES_BASE}/{message_a.pk}/")
        assert resp.status_code == 204, resp.content
        assert not TicketMessage.objects.filter(pk=message_a.pk).exists()


# ---------------------------------------------------------------------------
# Tests — Permissions
# ---------------------------------------------------------------------------
class TestSupportPermissions:

    def test_cashier_cannot_view_tickets(
        self, client, cashier_a, tenant_a, ticket_a
    ):
        """CASHIER n'a pas `support.view` → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{TICKETS_BASE}/")
        assert resp.status_code == 403

    def test_cashier_cannot_create_ticket(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{TICKETS_BASE}/",
            {
                "subject": "Hack",
                "category": "technical",
                "priority": "low",
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_cashier_cannot_view_messages(
        self, client, cashier_a, tenant_a, message_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{MESSAGES_BASE}/")
        assert resp.status_code == 403

    def test_cashier_cannot_create_message(
        self, client, cashier_a, tenant_a, ticket_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{MESSAGES_BASE}/",
            {
                "ticket": str(ticket_a.pk),
                "body": "Hack",
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{TICKETS_BASE}/")
        assert resp.status_code == 401