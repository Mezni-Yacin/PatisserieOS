"""Ajoute `subscriptions.manage` à BUSINESS_OWNER et ADMIN.

Raison : un tenant (owner/admin) doit pouvoir souscrire/annuler son
propre abonnement SaaS. Le catalogue de plans reste protégé par
`subscriptions.manage`, mais on étend le rôle pour permettre la
gestion du propre abonnement du tenant.
"""

from django.db import migrations


ROLE_CODES = ["BUSINESS_OWNER", "ADMIN"]
NEW_PERMISSION = "subscriptions.manage"


def add_permission(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")
    RolePermission = apps.get_model("permissions", "RolePermission")

    perm = Permission.objects.filter(code=NEW_PERMISSION).first()
    if perm is None:
        # Sécurité : si le seed 0002 n'a pas tourné (cas anormal), on skip.
        return

    for role_code in ROLE_CODES:
        role = Role.objects.filter(
            tenant__isnull=True, code=role_code, is_system=True
        ).first()
        if role is None:
            continue
        RolePermission.objects.get_or_create(role=role, permission=perm)


def remove_permission(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")
    RolePermission = apps.get_model("permissions", "RolePermission")

    perm = Permission.objects.filter(code=NEW_PERMISSION).first()
    if perm is None:
        return

    RolePermission.objects.filter(
        role__tenant__isnull=True,
        role__code__in=ROLE_CODES,
        permission=perm,
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("permissions", "0003_add_permissions_module"),
    ]

    operations = [
        migrations.RunPython(add_permission, reverse_code=remove_permission),
    ]