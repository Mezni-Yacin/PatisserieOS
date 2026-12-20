"""Ajoute les permissions reviews au BUSINESS_OWNER et CASHIER."""

from django.db import migrations


ALL_PERMS = [
    ("reviews.view", "Voir les avis clients", "reviews"),
    ("reviews.manage", "Gérer les avis clients", "reviews"),
]

ROLE_PERMS = {
    "BUSINESS_OWNER": ["reviews.view", "reviews.manage"],
    "MANAGER":        ["reviews.view", "reviews.manage"],
    # Le caissier peut consulter (retour client en face-à-face) mais
    # pas modérer (réponse / approbation = décision hiérarchique).
    "CASHIER":        ["reviews.view"],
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
        ("permissions", "0011_add_qr_codes_permissions"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]