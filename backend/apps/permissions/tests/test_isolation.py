"""Tests d'isolation multi-tenant."""

import pytest

from apps.branches.models import Branch
from apps.core.models import (
    TenantIsolationError,
    tenant_context,
    unsafe_unscoped_context,
)


@pytest.mark.django_db
class TestTenantIsolation:
    def test_fail_closed_without_context(self, tenant_a, branch_a, tenant_b, branch_b):
        """Sans contexte tenant → aucune donnée visible."""
        assert Branch.objects.count() == 0

    def test_isolation_read(self, tenant_a, branch_a, tenant_b, branch_b):
        """Chaque tenant ne voit que ses branches."""
        with tenant_context(tenant_a.id):
            assert list(Branch.objects.values_list("code", flat=True)) == ["A-1"]

        with tenant_context(tenant_b.id):
            assert list(Branch.objects.values_list("code", flat=True)) == ["B-1"]

    def test_bypass_explicit(self, tenant_a, branch_a, tenant_b, branch_b):
        """Bypass explicite → toutes les branches."""
        with unsafe_unscoped_context():
            assert Branch.objects.count() == 2

    def test_write_cross_tenant_blocked(
        self, tenant_a, branch_a, tenant_b, branch_b
    ):
        """Écrire dans un tenant B depuis un contexte tenant A → refus."""
        with pytest.raises(TenantIsolationError):
            with tenant_context(tenant_a.id):
                Branch.objects.create(
                    code="INTRUS",
                    name={"fr": "Intrus"},
                    phone="+216 99 999 999",
                    governorate="tunis",
                    city="Tunis",
                    address_line="X",
                    tenant=tenant_b,
                )

    def test_unscoped_objects_returns_all(
        self, tenant_a, branch_a, tenant_b, branch_b
    ):
        """unscoped_objects contourne l'isolation."""
        assert Branch.unscoped_objects.count() == 2