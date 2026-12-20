"""Ajoute `audit.view` au BUSINESS_OWNER (et MANAGER si présent)."""

from django.db import migrations


ALL_PERMS = [
    ("audit.view", "Voir le journal d'audit", "audit_logs"),
]

# Journal d'audit = outil de conformité / supervision. Réservé à la
# direction. CASHIER et PASTRY_CHEF n'y ont pas accès.
ROLE_PERMS = {
    "BUSINESS_OWNER": ["audit.view"],
    "MANAGER":        ["audit.view"],  # ignoré si absent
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
        ("permissions", "0017_add_support_permissions"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]