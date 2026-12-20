"""Ajoute `coupons.view` et `coupons.manage` au rôle BUSINESS_OWNER."""

from django.db import migrations


PERMISSIONS = [
    ("coupons.view", "Voir les coupons", "coupons"),
    ("coupons.manage", "Gérer les coupons", "coupons"),
]


def add_permissions(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")

    role = Role.objects.filter(code="BUSINESS_OWNER").first()

    for code, name, module in PERMISSIONS:
        perm, _ = Permission.objects.get_or_create(
            code=code,
            defaults={"name": name, "module": module},
        )
        if role is not None:
            role.permissions.add(perm)


def remove_permissions(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Permission.objects.filter(code__in=[p[0] for p in PERMISSIONS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("permissions", "0008_add_promotions_manage_permission"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]