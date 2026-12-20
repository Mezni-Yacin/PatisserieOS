"""Tests API audit_logs — AuditLog (read-only + filters + summary + by_entity)."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit_logs.models import AuditLog
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

AUDIT_BASE = "/api/v1/audit/audit-logs"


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
        email="owner-aud@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 281 101",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-aud@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 281 102",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def owner_b(tenant_b):
    u = User.objects.create_user(
        email="owner-b-aud@x.tn", password="secret123",
        first_name="Owner", last_name="B",
        phone="+216 99 281 103",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_b, is_active=True)
    return u


def _make_log(tenant, actor, **overrides):
    """Helper : crée un AuditLog (immutable → create works, update fails)."""
    defaults = {
        "tenant": tenant,
        "actor": actor,
        "actor_label": actor.email if actor else "",
        "action": "invoice.issued",
        "entity_type": "Invoice",
        "entity_id": "inv-001",
        "changes": {"total_ttc": {"old": "0.000", "new": "120.000"}},
        "severity": "info",
        "ip_address": "192.168.1.1",
        "user_agent": "TestClient/1.0",
        "request_id": "req-001",
    }
    defaults.update(overrides)
    return AuditLog.objects.create(**defaults)


@pytest.fixture
def log_a_info(tenant_a, branch_a, owner_a):
    return _make_log(
        tenant_a, owner_a,
        action="invoice.issued",
        entity_type="Invoice",
        entity_id="inv-a-1",
        severity="info",
        request_id="req-a-1",
    )


@pytest.fixture
def log_a_warning(tenant_a, branch_a, owner_a):
    return _make_log(
        tenant_a, owner_a,
        action="order.created",
        entity_type="Order",
        entity_id="ord-a-1",
        severity="warning",
        request_id="req-a-2",
    )


@pytest.fixture
def log_a_critical(tenant_a, branch_a, owner_a):
    return _make_log(
        tenant_a, owner_a,
        action="role.deleted",
        entity_type="Role",
        entity_id="role-a-1",
        severity="critical",
        request_id="req-a-3",
    )


@pytest.fixture
def log_b(tenant_b, branch_b, owner_b):
    return _make_log(
        tenant_b, owner_b,
        action="invoice.issued",
        entity_type="Invoice",
        entity_id="inv-b-1",
        severity="info",
        request_id="req-b-1",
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
class TestAuditLogReadAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, log_a_info, log_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [l["id"] for l in resp.data["results"]]
        assert str(log_a_info.id) in ids
        assert str(log_b.id) not in ids

    def test_cannot_retrieve_other_tenant_log(
        self, client, owner_a, tenant_a, log_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/{log_b.pk}/")
        assert resp.status_code == 404

    def test_filter_by_severity(
        self, client, owner_a, tenant_a,
        log_a_info, log_a_critical,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/?severity=critical")
        assert resp.status_code == 200, resp.content
        ids = [l["id"] for l in resp.data["results"]]
        assert str(log_a_critical.id) in ids
        assert str(log_a_info.id) not in ids

    def test_filter_by_action(
        self, client, owner_a, tenant_a,
        log_a_info, log_a_warning,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/?action=order.created")
        assert resp.status_code == 200, resp.content
        ids = [l["id"] for l in resp.data["results"]]
        assert str(log_a_warning.id) in ids
        assert str(log_a_info.id) not in ids

    def test_filter_by_entity_type(
        self, client, owner_a, tenant_a,
        log_a_info, log_a_warning,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/?entity_type=Order")
        assert resp.status_code == 200, resp.content
        ids = [l["id"] for l in resp.data["results"]]
        assert str(log_a_warning.id) in ids
        assert str(log_a_info.id) not in ids

    def test_filter_by_actor(
        self, client, owner_a, tenant_a, log_a_info
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/?actor={owner_a.pk}")
        assert resp.status_code == 200, resp.content
        ids = [l["id"] for l in resp.data["results"]]
        assert str(log_a_info.id) in ids

    def test_filter_by_request_id(
        self, client, owner_a, tenant_a, log_a_info
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/?request_id=req-a-1")
        assert resp.status_code == 200, resp.content
        ids = [l["id"] for l in resp.data["results"]]
        assert str(log_a_info.id) in ids

    def test_filter_by_date_range(
        self, client, owner_a, tenant_a,
        log_a_info, log_a_warning,
    ):
        """
        Modifie `created_at` par queryset.update (bypass save() — OK car
        on n'utilise pas l'API). Log 1 = hier, log 2 = il y a 3 jours.
        """
        yesterday = timezone.now() - timedelta(days=1)
        three_days_ago = timezone.now() - timedelta(days=3)
        AuditLog.objects.filter(pk=log_a_info.pk).update(created_at=yesterday)
        AuditLog.objects.filter(pk=log_a_warning.pk).update(created_at=three_days_ago)

        date_from = (timezone.now() - timedelta(days=2)).date().isoformat()

        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/?date_from={date_from}")
        assert resp.status_code == 200, resp.content
        ids = [l["id"] for l in resp.data["results"]]
        assert str(log_a_info.id) in ids
        assert str(log_a_warning.id) not in ids


# ---------------------------------------------------------------------------
# Tests — ReadOnly (aucune écriture autorisée)
# ---------------------------------------------------------------------------
class TestAuditLogReadOnlyAPI:

    def test_post_not_allowed(self, client, owner_a, tenant_a):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{AUDIT_BASE}/",
            {
                "action": "test.action",
                "entity_type": "Test",
                "entity_id": "x-1",
                "severity": "info",
            },
            format="json",
        )
        assert resp.status_code == 405, resp.content

    def test_patch_not_allowed(
        self, client, owner_a, tenant_a, log_a_info
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.patch(
            f"{AUDIT_BASE}/{log_a_info.pk}/",
            {"severity": "critical"},
            format="json",
        )
        assert resp.status_code == 405, resp.content

    def test_delete_not_allowed(
        self, client, owner_a, tenant_a, log_a_info
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"{AUDIT_BASE}/{log_a_info.pk}/")
        assert resp.status_code == 405, resp.content


# ---------------------------------------------------------------------------
# Tests — Action summary
# ---------------------------------------------------------------------------
class TestAuditLogSummaryAPI:

    def test_summary_counts(
        self, client, owner_a, tenant_a,
        log_a_info, log_a_warning, log_a_critical,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/summary/")
        assert resp.status_code == 200, resp.content

        assert resp.data["count"] == 3
        sev = resp.data["by_severity"]
        assert sev["info"] == 1
        assert sev["warning"] == 1
        assert sev["critical"] == 1

        # top_actions : 3 actions distinctes
        actions = {row["action"] for row in resp.data["top_actions"]}
        assert actions == {"invoice.issued", "order.created", "role.deleted"}

    def test_summary_with_severity_filter(
        self, client, owner_a, tenant_a,
        log_a_info, log_a_warning, log_a_critical,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/summary/?severity=critical")
        assert resp.status_code == 200, resp.content
        assert resp.data["count"] == 1
        assert resp.data["by_severity"] == {"critical": 1}

    def test_summary_empty_returns_zeros(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/summary/")
        assert resp.status_code == 200, resp.content
        assert resp.data["count"] == 0
        assert resp.data["by_severity"] == {}
        assert resp.data["top_actions"] == []


# ---------------------------------------------------------------------------
# Tests — Action by_entity
# ---------------------------------------------------------------------------
class TestAuditLogByEntityAPI:

    def test_by_entity_returns_history(
        self, client, owner_a, tenant_a, log_a_info
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"{AUDIT_BASE}/by-entity/"
            f"?entity_type=Invoice&entity_id={log_a_info.entity_id}"
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["entity_type"] == "Invoice"
        assert resp.data["entity_id"] == log_a_info.entity_id
        assert resp.data["count"] == 1
        ids = [l["id"] for l in resp.data["results"]]
        assert str(log_a_info.id) in ids

    def test_by_entity_missing_params_returns_400(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/by-entity/")
        assert resp.status_code == 400
        assert "entity_type" in str(resp.data).lower()

    def test_by_entity_no_match_returns_empty(
        self, client, owner_a, tenant_a, log_a_info
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"{AUDIT_BASE}/by-entity/"
            f"?entity_type=NonExistent&entity_id=zzz"
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["count"] == 0
        assert resp.data["results"] == []


# ---------------------------------------------------------------------------
# Tests — Permissions
# ---------------------------------------------------------------------------
class TestAuditLogPermissions:

    def test_cashier_cannot_view_audit_logs(
        self, client, cashier_a, tenant_a, log_a_info
    ):
        """CASHIER n'a pas `audit.view` → 403."""
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/")
        assert resp.status_code == 403

    def test_cashier_cannot_view_summary(
        self, client, cashier_a, tenant_a, log_a_info
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{AUDIT_BASE}/summary/")
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{AUDIT_BASE}/")
        assert resp.status_code == 401