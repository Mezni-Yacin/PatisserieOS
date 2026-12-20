"""Tests API invoices — Invoice (CRUD + issue/cancel + download)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.invoices.models import Invoice
from apps.permissions.models import Role, UserRole
from apps.tenants.models import Tenant


pytestmark = pytest.mark.django_db

INVOICES_BASE = "/api/v1/finance/invoices"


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
        email="owner-inv@x.tn", password="secret123",
        first_name="Owner", last_name="A",
        phone="+216 99 280 901",
    )
    role = Role.objects.get(code="BUSINESS_OWNER", is_system=True)
    UserRole.objects.create(user=u, role=role, tenant=tenant_a, is_active=True)
    return u


@pytest.fixture
def cashier_a(tenant_a, branch_a):
    u = User.objects.create_user(
        email="cashier-inv@x.tn", password="secret123",
        first_name="Cashier", last_name="A",
        phone="+216 99 280 902",
    )
    role = Role.objects.get(code="CASHIER", is_system=True)
    UserRole.objects.create(
        user=u, role=role, tenant=tenant_a, branch=branch_a, is_active=True
    )
    return u


def _bulk_create_invoice(tenant, branch, **overrides):
    """Crée une facture via bulk_create (bypass save() → full_clean())."""
    defaults = {
        "tenant_id": tenant.id,
        "branch_id": branch.id,
        "invoice_number": "SAMPLE-001",
        "invoice_type": "b2c_receipt",
        "status": "draft",
        "issuer_tax_id": "123456789",
        "customer_name": "Initial Customer",
        "customer_tax_id": "",
        "customer_address": "",
        "subtotal_ht": Decimal("100.000"),
        "vat_amount": Decimal("19.000"),
        "fiscal_stamp_amount": Decimal("1.000"),
        "total_ttc": Decimal("120.000"),
        "cancelled_reason": "",
    }
    defaults.update(overrides)
    inv = Invoice(**defaults)
    Invoice.unscoped_objects.bulk_create([inv])
    return Invoice.unscoped_objects.get(
        tenant_id=tenant.id,
        invoice_number=defaults["invoice_number"],
    )


@pytest.fixture
def parent_invoice_a(tenant_a, branch_a):
    """Facture parent (b2c, bulk — jamais re-save)."""
    return _bulk_create_invoice(
        tenant_a, branch_a,
        invoice_number="PARENT-A-001",
        invoice_type="b2c_receipt",
        status="draft",
    )


@pytest.fixture
def parent_invoice_b(tenant_b, branch_b):
    return _bulk_create_invoice(
        tenant_b, branch_b,
        invoice_number="PARENT-B-001",
        invoice_type="b2c_receipt",
        status="draft",
    )


@pytest.fixture
def sample_invoice_a(tenant_a, branch_a, parent_invoice_a):
    """Credit note (draft) — valide pour full_clean()."""
    return _bulk_create_invoice(
        tenant_a, branch_a,
        invoice_number="SAMPLE-A-001",
        invoice_type="credit_note",
        original_invoice_id=parent_invoice_a.id,
        fiscal_stamp_amount=Decimal("0.000"),
        total_ttc=Decimal("119.000"),
        status="draft",
    )


@pytest.fixture
def sample_invoice_a_issued(tenant_a, branch_a, parent_invoice_a):
    """Credit note (issued) avec issued_at."""
    return _bulk_create_invoice(
        tenant_a, branch_a,
        invoice_number="SAMPLE-A-002",
        invoice_type="credit_note",
        original_invoice_id=parent_invoice_a.id,
        fiscal_stamp_amount=Decimal("0.000"),
        total_ttc=Decimal("119.000"),
        status="issued",
        issued_at=timezone.now(),
    )


@pytest.fixture
def sample_invoice_a_with_pdf(tenant_a, branch_a, parent_invoice_a):
    """Credit note (issued) avec un PDF factice."""
    invoice = _bulk_create_invoice(
        tenant_a, branch_a,
        invoice_number="SAMPLE-A-PDF",
        invoice_type="credit_note",
        original_invoice_id=parent_invoice_a.id,
        fiscal_stamp_amount=Decimal("0.000"),
        total_ttc=Decimal("119.000"),
        status="issued",
        issued_at=timezone.now(),
    )
    invoice.pdf_file.save(
        "invoice.pdf", ContentFile(b"%PDF-1.4 fake"), save=True
    )
    return invoice


@pytest.fixture
def sample_invoice_b(tenant_b, branch_b):
    return _bulk_create_invoice(
        tenant_b, branch_b,
        invoice_number="SAMPLE-B-001",
        invoice_type="b2c_receipt",
        status="draft",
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
class TestInvoiceReadAPI:

    def test_list_scoped_to_tenant(
        self, client, owner_a, tenant_a, sample_invoice_a, sample_invoice_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{INVOICES_BASE}/")
        assert resp.status_code == 200, resp.content
        ids = [i["id"] for i in resp.data["results"]]
        assert str(sample_invoice_a.id) in ids
        assert str(sample_invoice_b.id) not in ids

    def test_cannot_retrieve_other_tenant_invoice(
        self, client, owner_a, tenant_a, sample_invoice_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{INVOICES_BASE}/{sample_invoice_b.pk}/")
        assert resp.status_code == 404

    def test_filter_by_status(
        self, client, owner_a, tenant_a,
        sample_invoice_a, sample_invoice_a_issued,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{INVOICES_BASE}/?status=issued")
        assert resp.status_code == 200, resp.content
        ids = [i["id"] for i in resp.data["results"]]
        assert str(sample_invoice_a_issued.id) in ids
        assert str(sample_invoice_a.id) not in ids

    def test_filter_by_invoice_type(
        self, client, owner_a, tenant_a,
        sample_invoice_a, sample_invoice_a_issued,
    ):
        _auth(client, owner_a, tenant_a.slug)

        resp = client.get(f"{INVOICES_BASE}/?invoice_type=credit_note")
        assert resp.status_code == 200, resp.content
        ids = [i["id"] for i in resp.data["results"]]
        assert str(sample_invoice_a_issued.id) in ids
        assert str(sample_invoice_a.id) in ids

        resp2 = client.get(f"{INVOICES_BASE}/?invoice_type=b2b_invoice")
        assert resp2.status_code == 200, resp2.content
        assert resp2.data["results"] == []


# ---------------------------------------------------------------------------
# Tests — Création
# ---------------------------------------------------------------------------
class TestInvoiceCreateAPI:

    def test_create_credit_note(
        self, client, owner_a, tenant_a, sample_invoice_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/",
            {
                "invoice_number": "CN-2025-001",
                "invoice_type": "credit_note",
                "original_invoice": str(sample_invoice_a.pk),
                "customer_name": "Alice Martin",
                "subtotal_ht": "100.000",
                "vat_amount": "19.000",
                "fiscal_stamp_amount": "0.000",
                "total_ttc": "119.000",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["status"] == "draft"
        assert resp.data["invoice_type"] == "credit_note"
        assert resp.data["original_invoice"] == str(sample_invoice_a.pk)

    def test_create_forces_draft_status(
        self, client, owner_a, tenant_a, sample_invoice_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/",
            {
                "invoice_number": "CN-FORCED",
                "invoice_type": "credit_note",
                "original_invoice": str(sample_invoice_a.pk),
                "customer_name": "Alice",
                "subtotal_ht": "100.000",
                "vat_amount": "19.000",
                "fiscal_stamp_amount": "0.000",
                "total_ttc": "119.000",
                "status": "issued",
            },
            format="json",
        )
        assert resp.status_code == 201, resp.content
        assert resp.data["status"] == "draft"
        assert resp.data["issued_at"] is None

    def test_create_with_arithmetic_mismatch_fails(
        self, client, owner_a, tenant_a, sample_invoice_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/",
            {
                "invoice_number": "CN-BAD-ARITH",
                "invoice_type": "credit_note",
                "original_invoice": str(sample_invoice_a.pk),
                "customer_name": "Alice",
                "subtotal_ht": "100.000",
                "vat_amount": "19.000",
                "fiscal_stamp_amount": "0.000",
                "total_ttc": "999.000",
            },
            format="json",
        )
        assert resp.status_code == 400
        assert "total_ttc" in str(resp.data).lower()

    def test_create_with_duplicate_number_fails(
        self, client, owner_a, tenant_a,
        sample_invoice_a, sample_invoice_b,
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/",
            {
                "invoice_number": sample_invoice_a.invoice_number,
                "invoice_type": "credit_note",
                "original_invoice": str(sample_invoice_a.pk),
                "customer_name": "Alice",
                "subtotal_ht": "100.000",
                "vat_amount": "19.000",
                "fiscal_stamp_amount": "0.000",
                "total_ttc": "119.000",
            },
            format="json",
        )
        assert resp.status_code == 400
        assert "invoice_number" in str(resp.data).lower()

    def test_create_with_cross_tenant_original_fails(
        self, client, owner_a, tenant_a, sample_invoice_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/",
            {
                "invoice_number": "CN-CROSS",
                "invoice_type": "credit_note",
                "original_invoice": str(sample_invoice_b.pk),
                "customer_name": "Alice",
                "subtotal_ht": "100.000",
                "vat_amount": "19.000",
                "fiscal_stamp_amount": "0.000",
                "total_ttc": "119.000",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_non_credit_note_without_origin_fails(
        self, client, owner_a, tenant_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/",
            {
                "invoice_number": "INV-NO-ORIGIN",
                "invoice_type": "b2c_receipt",
                "customer_name": "Alice",
                "subtotal_ht": "100.000",
                "vat_amount": "19.000",
                "fiscal_stamp_amount": "1.000",
                "total_ttc": "120.000",
            },
            format="json",
        )
        assert resp.status_code == 400

    def test_create_credit_note_with_stamp_fails(
        self, client, owner_a, tenant_a, sample_invoice_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/",
            {
                "invoice_number": "CN-STAMP",
                "invoice_type": "credit_note",
                "original_invoice": str(sample_invoice_a.pk),
                "customer_name": "Alice",
                "subtotal_ht": "100.000",
                "vat_amount": "19.000",
                "fiscal_stamp_amount": "1.000",
                "total_ttc": "120.000",
            },
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Tests — Action issue
# ---------------------------------------------------------------------------
class TestInvoiceIssueAPI:

    def test_issue_draft(
        self, client, owner_a, tenant_a, sample_invoice_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        assert sample_invoice_a.status == "draft"
        assert sample_invoice_a.issued_at is None

        resp = client.post(f"{INVOICES_BASE}/{sample_invoice_a.pk}/issue/")
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "issued"
        assert resp.data["issued_at"] is not None

        sample_invoice_a.refresh_from_db()
        assert sample_invoice_a.status == "issued"
        assert sample_invoice_a.issued_at is not None

    def test_issue_sets_issuer_tax_id_from_body(
        self, client, owner_a, tenant_a, branch_a, parent_invoice_a
    ):
        invoice = _bulk_create_invoice(
            tenant_a, branch_a,
            invoice_number="SAMPLE-NO-MF",
            invoice_type="credit_note",
            original_invoice_id=parent_invoice_a.id,
            fiscal_stamp_amount=Decimal("0.000"),
            total_ttc=Decimal("119.000"),
            issuer_tax_id="",
        )
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/{invoice.pk}/issue/",
            {"issuer_tax_id": "999888777"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        invoice.refresh_from_db()
        assert invoice.issuer_tax_id == "999888777"

    def test_issue_already_issued_fails(
        self, client, owner_a, tenant_a, sample_invoice_a_issued
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"{INVOICES_BASE}/{sample_invoice_a_issued.pk}/issue/")
        assert resp.status_code == 400
        assert "brouillon" in str(resp.data).lower()

    def test_issue_without_issuer_tax_id_fails(
        self, client, owner_a, tenant_a, branch_a
    ):
        invoice = _bulk_create_invoice(
            tenant_a, branch_a,
            invoice_number="SAMPLE-NO-MF-2",
            issuer_tax_id="",
        )
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(f"{INVOICES_BASE}/{invoice.pk}/issue/")
        assert resp.status_code == 400
        assert "issuer_tax_id" in str(resp.data).lower()


# ---------------------------------------------------------------------------
# Tests — Action cancel
# ---------------------------------------------------------------------------
class TestInvoiceCancelAPI:

    def test_cancel_draft(
        self, client, owner_a, tenant_a, sample_invoice_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/{sample_invoice_a.pk}/cancel/",
            {"reason": "Client a changé d'avis"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "cancelled"
        assert resp.data["cancelled_at"] is not None
        assert resp.data["cancelled_reason"] == "Client a changé d'avis"

    def test_cancel_issued(
        self, client, owner_a, tenant_a, sample_invoice_a_issued
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/{sample_invoice_a_issued.pk}/cancel/",
            {"reason": "Erreur de facturation"},
            format="json",
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["status"] == "cancelled"

    def test_cancel_without_reason_fails(
        self, client, owner_a, tenant_a, sample_invoice_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/{sample_invoice_a.pk}/cancel/",
            {"reason": ""},
            format="json",
        )
        assert resp.status_code == 400

    def test_cancel_already_cancelled_fails(
        self, client, owner_a, tenant_a, sample_invoice_a
    ):
        _auth(client, owner_a, tenant_a.slug)
        client.post(
            f"{INVOICES_BASE}/{sample_invoice_a.pk}/cancel/",
            {"reason": "First"},
            format="json",
        )
        resp = client.post(
            f"{INVOICES_BASE}/{sample_invoice_a.pk}/cancel/",
            {"reason": "Second"},
            format="json",
        )
        assert resp.status_code == 400
        assert "déjà" in str(resp.data).lower()


# ---------------------------------------------------------------------------
# Tests — Action download
# ---------------------------------------------------------------------------
class TestInvoiceDownloadAPI:

    def test_download_returns_url(
        self, client, owner_a, tenant_a, sample_invoice_a_with_pdf
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"{INVOICES_BASE}/{sample_invoice_a_with_pdf.pk}/download/"
        )
        assert resp.status_code == 200, resp.content
        assert resp.data["id"] == str(sample_invoice_a_with_pdf.pk)
        assert "file_url" in resp.data
        assert resp.data["file_url"].endswith(".pdf")

    def test_download_without_pdf_returns_400(
        self, client, owner_a, tenant_a, sample_invoice_a_issued
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(
            f"{INVOICES_BASE}/{sample_invoice_a_issued.pk}/download/"
        )
        assert resp.status_code == 400
        assert "pdf" in str(resp.data).lower()

    def test_download_other_tenant_404(
        self, client, owner_a, tenant_a, sample_invoice_b
    ):
        _auth(client, owner_a, tenant_a.slug)
        resp = client.get(f"{INVOICES_BASE}/{sample_invoice_b.pk}/download/")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — Permissions
# ---------------------------------------------------------------------------
class TestInvoicePermissions:

    def test_cashier_can_view_invoices(
        self, client, cashier_a, tenant_a, sample_invoice_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.get(f"{INVOICES_BASE}/")
        assert resp.status_code == 200, resp.content

    def test_cashier_cannot_create_invoice(
        self, client, cashier_a, tenant_a, sample_invoice_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/",
            {
                "invoice_number": "HACK-CN",
                "invoice_type": "credit_note",
                "original_invoice": str(sample_invoice_a.pk),
                "customer_name": "Hack",
                "subtotal_ht": "100.000",
                "vat_amount": "19.000",
                "fiscal_stamp_amount": "0.000",
                "total_ttc": "119.000",
            },
            format="json",
        )
        assert resp.status_code == 403

    def test_cashier_cannot_issue(
        self, client, cashier_a, tenant_a, sample_invoice_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(f"{INVOICES_BASE}/{sample_invoice_a.pk}/issue/")
        assert resp.status_code == 403

    def test_cashier_cannot_cancel(
        self, client, cashier_a, tenant_a, sample_invoice_a
    ):
        _auth(client, cashier_a, tenant_a.slug)
        resp = client.post(
            f"{INVOICES_BASE}/{sample_invoice_a.pk}/cancel/",
            {"reason": "hack"},
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_rejected(self, client):
        resp = client.get(f"{INVOICES_BASE}/")
        assert resp.status_code == 401