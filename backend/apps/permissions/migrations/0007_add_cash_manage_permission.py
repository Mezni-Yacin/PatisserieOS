"""Ajoute `cash.manage` (gestion des caisses) aux rôles managers.

Raison : `cash.open` / `cash.close` sont donnés au CASHIER pour opérer une
session. La création/suppression des caisses (`CashRegister`) doit rester
réservée aux managers (STORE_MANAGER, ADMIN, BUSINESS_OWNER, SUPER_ADMIN).
"""

from django.db import migrations


NEW_PERMISSION = {
    "code": "cash.manage",
    "module": "cash",
    "name": {
        "fr": "Gérer les caisses",
        "en": "Manage cash registers",
    },
}

ROLE_CODES = ["SUPER_ADMIN", "BUSINESS_OWNER", "ADMIN", "STORE_MANAGER"]


def add_permission(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")
    RolePermission = apps.get_model("permissions", "RolePermission")

    perm, _ = Permission.objects.get_or_create(
        code=NEW_PERMISSION["code"],
        defaults={
            "module": NEW_PERMISSION["module"],
            "name": NEW_PERMISSION["name"],
            "description": {},
        },
    )

    for role_code in ROLE_CODES:
        role = Role.objects.filter(
            tenant__isnull=True, code=role_code, is_system=True
        ).first()
        if role is None:
            continue
        RolePermission.objects.get_or_create(role=role, permission=perm)


def remove_permission(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    RolePermission = apps.get_model("permissions", "RolePermission")

    perm = Permission.objects.filter(code=NEW_PERMISSION["code"]).first()
    if perm is None:
        return
    RolePermission.objects.filter(permission=perm).delete()
    perm.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("permissions", "0006_add_carts_permissions"),
    ]

    operations = [
        migrations.RunPython(add_permission, reverse_code=remove_permission),
    ]