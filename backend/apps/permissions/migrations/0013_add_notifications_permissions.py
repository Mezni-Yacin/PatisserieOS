"""Ajoute `notifications.view` à tous les rôles et `notifications.manage` aux owners/managers."""

from django.db import migrations


ALL_PERMS = [
    ("notifications.view", "Voir ses notifications", "notifications"),
    ("notifications.manage", "Envoyer des notifications", "notifications"),
]

MANAGE_ROLES = ("BUSINESS_OWNER", "MANAGER")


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

    # FIX: tout le monde reçoit `notifications.view`
    # (chaque user doit pouvoir voir ses propres notifications et gérer ses
    #  device-tokens).
    view_perm = code_to_perm["notifications.view"]
    for role in Role.objects.all():
        role.permissions.add(view_perm)

    # `notifications.manage` : seulement owner/manager (envoi de notifications)
    manage_perm = code_to_perm["notifications.manage"]
    for role_code in MANAGE_ROLES:
        role = Role.objects.filter(code=role_code).first()
        if role is not None:
            role.permissions.add(manage_perm)


def remove_permissions(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Permission.objects.filter(code__in=[c for c, _, _ in ALL_PERMS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("permissions", "0012_add_reviews_permissions"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]