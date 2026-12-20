"""Tests RBAC (permissions par rôle)."""

import pytest

from apps.core.models import tenant_context
from apps.permissions.models import UserPermissionOverride
from apps.permissions.services import get_user_permissions, has_permission


@pytest.mark.django_db
class TestRBAC:
    def test_unauthenticated_has_no_permission(self):
        from django.contrib.auth.models import AnonymousUser
        user = AnonymousUser()
        assert get_user_permissions(user, tenant_id=None) == set()

    def test_platform_admin_has_all(self, tenant_a):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        admin = User.objects.create_user(
            email="super@x.tn", password="x",
            first_name="Super", last_name="Admin",
            is_platform_admin=True,
        )
        perms = get_user_permissions(admin, tenant_id=tenant_a.id)
        assert "orders.create" in perms
        assert "pos.sell" in perms

    def test_owner_has_tenant_permissions(
        self, tenant_a, user_owner, owner_in_a
    ):
        perms = get_user_permissions(user_owner, tenant_id=tenant_a.id)
        assert "orders.create" in perms
        assert "products.create" in perms
        assert "pos.sell" in perms

    def test_cashier_has_limited_permissions(
        self, tenant_a, branch_a, user_cashier, cashier_in_a
    ):
        perms = get_user_permissions(
            user_cashier, tenant_id=tenant_a.id, branch_id=branch_a.id
        )
        assert "pos.sell" in perms
        assert "cash.open" in perms
        # Un caissier ne peut pas créer de produits
        assert "products.create" not in perms

    def test_cashier_cannot_access_another_tenant(
        self, tenant_a, tenant_b, branch_a, user_cashier, cashier_in_a
    ):
        perms = get_user_permissions(user_cashier, tenant_id=tenant_b.id)
        assert perms == set()

    def test_override_deny_wins(
        self, tenant_a, user_owner, owner_in_a
    ):
        """Un DENY override retire une permission du rôle."""
        from apps.permissions.models import Permission
        perm = Permission.objects.get(code="orders.create")
        UserPermissionOverride.objects.create(
            user=user_owner,
            permission=perm,
            tenant=tenant_a,
            effect=UserPermissionOverride.Effect.DENY,
        )
        perms = get_user_permissions(user_owner, tenant_id=tenant_a.id)
        assert "orders.create" not in perms
        # Les autres restent
        assert "products.create" in perms

    def test_has_permission_helper(
        self, tenant_a, user_owner, owner_in_a
    ):
        assert has_permission(user_owner, "orders.create", tenant_id=tenant_a.id)
        assert not has_permission(user_owner, "unlikely.code", tenant_id=tenant_a.id)