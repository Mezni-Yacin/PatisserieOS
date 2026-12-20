"""Ajoute `analytics.view` au BUSINESS_OWNER et MANAGER."""

from django.db import migrations


ALL_PERMS = [
    ("analytics.view", "Voir les métriques analytiques", "analytics"),
]

# Qui peut lire les dashboards ?
#   - BUSINESS_OWNER : oui (décideur)
#   - MANAGER        : oui (pilotage opérationnel)
#   - CASHIER        : non (pas de besoin dashboard)
#   - PASTRY_CHEF    : non
ROLE_PERMS = {
    "BUSINESS_OWNER": ["analytics.view"],
    "MANAGER":        ["analytics.view"],
}


def add_permissions(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")

    code_to_perm = {}
    for code, name, module in ALL_PERMS:
        perm, _ = Permission.objects.get_or_create(
            code=code,
            defaults={"name": name, "module": module},
        )
        code_to_perm[code] = perm

    for role_code, codes in ROLE_PERMS.items():
        role = Role.objects.filter(code=role_code).first()
        if role is None:
            continue
        for code in codes:
            role.permissions.add(code_to_perm[code])


def remove_permissions(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Permission.objects.filter(code__in=[c for c, _, _ in ALL_PERMS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("permissions", "0013_add_notifications_permissions"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]