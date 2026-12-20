"""Ajoute les permissions loyalty au BUSINESS_OWNER et CASHIER."""

from django.db import migrations


# (code, name, module)
ALL_PERMS = [
    ("loyalty.view", "Voir la fidélité", "loyalty"),
    ("loyalty.manage", "Gérer le programme de fidélité", "loyalty"),
    ("loyalty.redeem", "Utiliser des points de fidélité", "loyalty"),
]

# Attribution par rôle
ROLE_PERMS = {
    "BUSINESS_OWNER": ["loyalty.view", "loyalty.manage", "loyalty.redeem"],
    "CASHIER":        ["loyalty.view", "loyalty.redeem"],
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
        ("permissions", "0009_add_coupons_manage_permission"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]