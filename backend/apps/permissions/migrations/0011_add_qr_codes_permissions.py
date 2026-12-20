"""Ajoute les permissions qr_codes au BUSINESS_OWNER et CASHIER."""

from django.db import migrations


ALL_PERMS = [
    ("qr_codes.view", "Voir les QR codes", "qr_codes"),
    ("qr_codes.manage", "Gérer les QR codes", "qr_codes"),
]

ROLE_PERMS = {
    "BUSINESS_OWNER": ["qr_codes.view", "qr_codes.manage"],
    # Le caissier peut consulter (impression, régénération, aide client)
    "CASHIER": ["qr_codes.view"],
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
        ("permissions", "0010_add_loyalty_permissions"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]