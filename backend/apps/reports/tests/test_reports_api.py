"""Tests API reports — ReportExport (CRUD + download + permissions)."""

from datetime import date, timedelta

import pytest
from django.core.files.base import ContentFile
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.reports.models import ReportExport
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

REPORTS_BASE = "/api/v1/reports/report-exports"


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
        email="owner-rpt@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 280 801",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-rpt@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 280 802",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


@pytest.fixture
def pending_report_a(tenant_a, branch_a, owner_a):
    """Rapport créé mais pas encore traité par Celery."""
    with tenant_context(tenant_a.id):
        return ReportExport.objects.create(
            tenant_id=tenant_a.id,
            branch_id=branch_a.id,
            requested_by=owner_a,
            report_type="sales",
            export_format="pdf",
            period_start=date.today() - timedelta(days=30),
            period_end=date.today(),
            status="pending",
        )


@pytest.fixture
def ready_report_a(tenant_a, branch_a, owner_a):
    """Rapport prêt avec un fichier factice."""
    with tenant_context(tenant_a.id):
        report = ReportExport.objects.create(
            tenant_id=tenant_a.id,
            branch_id=branch_a.id,
            requested_by=owner_a,
            report_type="vat",
            export_format="csv",
            period_start=date.today() - timedelta(days=30),
            period_end=date.today(),
            status="ready",
        )
        report.file.save(
            "vat_report.csv", ContentFile(b"col1,col2\n1,2\n"), save=True
        )
        return report


@pytest.fixture
def report_b(tenant_b, branch_b):
    with tenant_context(tenant_b.id):
        return ReportExport.objects.create(
            tenant_id=tenant_b.id,
            branch_id=branch_b.id,
            report_type="sales",
            export_format="pdf",
            period_start=date.today() - timedelta(days=10),
            period_end=date.today(),
            status="pending",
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
class TestReportExportReadAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, pending_report_a, report_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REPORTS_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [r["id"] for r in resp.data["results"]]
        assert str(pending_report_a.id) in ids
        assert str(report_b.id) not in ids

    def test_cannot_retrieve_other_tenant_report(
        self, client, owner_a, tenant_a, report_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REPORTS_BASE}/{report_b.pk}/")
        assert resp.status_code == 404

    def test_filter_by_status(
        self, client, owner_a, tenant_a,
        pending_report_a, ready_report_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REPORTS_BASE}/?status=ready")
        assert resp.status_code == 200, resp.content
        ids = [r["id"] for r in resp.data["results"]]
        assert str(ready_report_a.id) in ids
        assert str(pending_report_a.id) not in ids

    def test_filter_by_report_type(
        self, client, owner_a, tenant_a,
        pending_report_a, ready_report_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REPORTS_BASE}/?report_type=vat")
        assert resp.status_code == 200, resp.content
        ids = [r["id"] for r in resp.data["results"]]
        assert str(ready_report_a.id) in ids
        assert str(pending_report_a.id) not in ids

    def test_is_ready_flag(
        self, client, owner_a, tenant_a,
        pending_report_a, ready_report_a,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REPORTS_BASE}/")
        assert resp.status_code == 200, resp.content
        by_id = {r["id"]: r for r in resp.data["results"]}
        assert by_id[str(ready_report_a.id)]["is_ready"] is True
        assert by_id[str(pending_report_a.id)]["is_ready"] is False


# ---------------------------------------------------------------------------
# Tests — Création
# ---------------------------------------------------------------------------
class TestReportExportCreateAPI:

    def test_create_report(
        self, client, owner_a, tenant_a, branch_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        today = date.today()
        resp = client.post(
            f"{REPORTS_BASE}/",
            {
                "branch": str(branch_a.pk),
                "report_type": "sales",
                "export_format": "pdf",
                "period_start": (today - timedelta(days=30)).isoformat(),
                "period_end": today.isoformat(),
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["report_type"] == "sales"
        assert resp.data["status"] == "pending"
        assert resp.data["is_ready"] is False
        # requested_by auto-set à owner_a
        assert resp.data["requested_by"] == str(owner_a.pk)

    def test_create_default_status_is_pending(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        today = date.today()
        resp = client.post(
            f"{REPORTS_BASE}/",
            {
                "report_type": "inventory",
                "export_format": "xlsx",
                "period_start": today.isoformat(),
                "period_end": today.isoformat(),
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["status"] == "pending"

    def test_create_with_end_before_start_fails(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        today = date.today()
        resp = client.post(
            f"{REPORTS_BASE}/",
            {
                "report_type": "sales",
                "export_format": "pdf",
                "period_start": today.isoformat(),
                "period_end": (today - timedelta(days=10)).isoformat(),
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_with_cross_tenant_branch_fails(
        self, client, owner_a, tenant_a, branch_b
    ):
        """Un branch d'un autre tenant → 400 (invalid pk)."""
        _auth(client, owner_a, tenant_a.slug)
        today = date.today()
        resp = client.post(
            f"{REPORTS_BASE}/",
            {
                "branch": str(branch_b.pk),
                "report_type": "sales",
                "export_format": "pdf",
                "period_start": (today - timedelta(days=30)).isoformat(),
                "period_end": today.isoformat(),
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_status_and_file_cannot_be_set_by_client(
        self, client, owner_a, tenant_a
    ):
        """Les champs Celery sont read_only — ignorés silencieusement."""
        _auth(client, owner_a, tenant_a.slug)
        today = date.today()
        resp = client.post(
            f"{REPORTS_BASE}/",
            {
                "report_type": "sales",
                "export_format": "pdf",
                "period_start": today.isoformat(),
                "period_end": today.isoformat(),
                "status": "ready",          # ← ignoré
                "error_message": "hack",    # ← ignoré
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["status"] == "pending"
        assert resp.data["error_message"] == ""


# ---------------------------------------------------------------------------
# Tests — Delete
# ---------------------------------------------------------------------------
class TestReportExportDeleteAPI:

    def test_delete_report(
        self, client, owner_a, tenant_a, pending_report_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"{REPORTS_BASE}/{pending_report_a.pk}/")
        assert resp.status_code == 204, resp.content
        assert not ReportExport.unscoped_objects.filter(
            pk=pending_report_a.pk
        ).exists()

    def test_cannot_delete_other_tenant_report(
        self, client, owner_a, tenant_a, report_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.delete(f"{REPORTS_BASE}/{report_b.pk}/")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — Action download
# ---------------------------------------------------------------------------
class TestReportExportDownloadAPI:

    def test_download_ready_returns_url(
        self, client, owner_a, tenant_a, ready_report_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REPORTS_BASE}/{ready_report_a.pk}/download/")
        assert resp.status_code == 200, resp.content
        assert resp.data["id"] == str(ready_report_a.pk)
        assert resp.data["report_type"] == "vat"
        assert resp.data["export_format"] == "csv"
        assert "file_url" in resp.data
        assert resp.data["file_url"].endswith(".csv")

    def test_download_pending_returns_400(
        self, client, owner_a, tenant_a, pending_report_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REPORTS_BASE}/{pending_report_a.pk}/download/")
        assert resp.status_code == 400
        assert "prêt" in str(resp.data).lower()

    def test_download_other_tenant_404(
        self, client, owner_a, tenant_a, report_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{REPORTS_BASE}/{report_b.pk}/download/")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — Permissions
# ---------------------------------------------------------------------------
class TestReportExportPermissions:

    def test_cashier_cannot_view_reports(
        self, client, cashier_a, tenant_a, pending_report_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{REPORTS_BASE}/")
        assert resp.status_code == 403

    def test_cashier_cannot_create_report(
        self, client, cashier_a, tenant_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        today = date.today()
        resp = client.post(
            f"{REPORTS_BASE}/",
            {
                "report_type": "sales",
                "export_format": "pdf",
                "period_start": today.isoformat(),
                "period_end": today.isoformat(),
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_cashier_cannot_download(
        self, client, cashier_a, tenant_a, ready_report_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{REPORTS_BASE}/{ready_report_a.pk}/download/")
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{REPORTS_BASE}/")
        assert resp.status_code == 401