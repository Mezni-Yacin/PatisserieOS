"""Ajoute `subscriptions.manage_plans` (gestion du catalogue de plans).

Raison : `subscriptions.manage` a été donné à BUSINESS_OWNER pour
qu'il gère SON propre abonnement. Mais le catalogue de plans (`Plan`)
doit rester sous contrôle exclusif du SUPER_ADMIN. On sépare donc :

  - `subscriptions.manage`        → gérer SON abonnement (BUSINESS_OWNER, ADMIN)
  - `subscriptions.manage_plans`  → gérer le CATALOGUE de plans (SUPER_ADMIN)
"""

from django.db import migrations


NEW_PERMISSION = {
    "code": "subscriptions.manage_plans",
    "module": "subscriptions",
    "name": {
        "fr": "Gérer le catalogue de plans",
        "en": "Manage plans catalogue",
    },
}

# Seul le SUPER_ADMIN reçoit cette permission.
ROLE_CODES = ["SUPER_ADMIN"]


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
        ("permissions", "0004_add_subscription_manage"),
    ]

    operations = [
        migrations.RunPython(add_permission, reverse_code=remove_permission),
    ]