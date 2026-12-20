"""Ajoute `invoices.view` et `invoices.manage` au BUSINESS_OWNER (+ CASHIER view)."""

from django.db import migrations


ALL_PERMS = [
    ("invoices.view", "Voir les factures", "invoices"),
    ("invoices.manage", "Émettre / annuler / gérer les factures", "invoices"),
]

ROLE_PERMS = {
    "BUSINESS_OWNER": ["invoices.view", "invoices.manage"],
    "MANAGER":        ["invoices.view", "invoices.manage"],  # ignoré si absent
    "CASHIER":        ["invoices.view"],  # consultation uniquement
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
        ("permissions", "0015_add_reports_permissions"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]