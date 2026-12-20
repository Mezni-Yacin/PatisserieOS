"""Fixtures partagées pour les tests RBAC et isolation."""

import pytest
from django.contrib.auth import get_user_model

from apps.branches.models import Branch
from apps.core.models import tenant_context
from apps.permissions.models import Role, UserRole
from apps.tenants.models import Tenant

User = get_user_model()


@pytest.fixture
def tenant_a(db):
    return Tenant.objects.create(
        name="Pâtisserie A",
        slug="tenant-a",
        email="a@x.tn",
        phone="+216 22 111 111",   # ✅ 2x = valide
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def tenant_b(db):
    return Tenant.objects.create(
        name="Pâtisserie B",
        slug="tenant-b",
        email="b@x.tn",
        phone="+216 55 222 222",   # ✅ 5x = valide
        status=Tenant.Status.ACTIVE,
        is_active=True,
    )


@pytest.fixture
def branch_a(tenant_a):
    with tenant_context(tenant_a.id):
        return Branch.objects.create(
            code="A-1",
            name={"fr": "Succ A"},
            phone="+216 22 111 112",   # ✅ 2x = valide
            governorate="tunis",
            city="Tunis",
            address_line="Rue A",
        )


@pytest.fixture
def branch_b(tenant_b):
    with tenant_context(tenant_b.id):
        return Branch.objects.create(
            code="B-1",
            name={"fr": "Succ B"},
            phone="+216 55 222 223",   # ✅ 5x = valide
            governorate="tunis",
            city="Tunis",
            address_line="Rue B",
        )


@pytest.fixture
def user_owner(db):
    return User.objects.create_user(
        email="owner@x.tn",
        password="x",
        first_name="Owner",
        last_name="A",
        phone="+216 99 999 991",       # ✅ 9x = valide
    )


@pytest.fixture
def user_cashier(db):
    return User.objects.create_user(
        email="cashier@x.tn",
        password="x",
        first_name="Cashier",
        last_name="B",
        phone="+216 99 999 992",       # ✅ 9x = valide
    )


@pytest.fixture
def role_owner():
    return Role.objects.get(code="BUSINESS_OWNER", is_system=True)


@pytest.fixture
def role_cashier():
    return Role.objects.get(code="CASHIER", is_system=True)


@pytest.fixture
def owner_in_a(user_owner, tenant_a, role_owner):
    return UserRole.objects.create(
        user=user_owner,
        role=role_owner,
        tenant=tenant_a,
        is_active=True,
    )


@pytest.fixture
def cashier_in_a(user_cashier, tenant_a, branch_a, role_cashier):
    return UserRole.objects.create(
        user=user_cashier,
        role=role_cashier,
        tenant=tenant_a,
        branch=branch_a,
        is_active=True,
    )