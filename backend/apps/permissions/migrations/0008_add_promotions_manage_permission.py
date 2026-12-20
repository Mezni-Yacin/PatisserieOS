"""Ajoute la permission `promotions.manage` au rôle BUSINESS_OWNER."""

from django.db import migrations


PERMISSION_CODE = "promotions.manage"
PERMISSION_NAME = "Gérer les promotions"
PERMISSION_MODULE = "promotions"
PERMISSION_DESCRIPTION = "Créer, modifier et supprimer les promotions."


def add_permission(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")

    perm, _ = Permission.objects.get_or_create(
        code=PERMISSION_CODE,
        defaults={
            "name": PERMISSION_NAME,
            "module": PERMISSION_MODULE,
            "description": PERMISSION_DESCRIPTION,
        },
    )

    # Attribuer au BUSINESS_OWNER
    role = Role.objects.filter(code="BUSINESS_OWNER").first()
    if role is not None:
        role.permissions.add(perm)


def remove_permission(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Permission.objects.filter(code=PERMISSION_CODE).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("permissions", "0007_add_cash_manage_permission"),
    ]

    operations = [
        migrations.RunPython(add_permission, remove_permission),
    ]