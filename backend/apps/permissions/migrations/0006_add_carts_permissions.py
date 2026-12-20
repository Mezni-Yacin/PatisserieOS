"""Ajoute les permissions carts.* à CASHIER et ADMIN.

Raison : un caissier (POS) doit pouvoir gérer les paniers au comptoir.
Un ADMIN doit aussi avoir accès complet.
"""

from django.db import migrations


NEW_PERMISSIONS = {
    "carts": [
        ("view", "Voir les paniers", "View carts"),
        ("update", "Modifier un panier", "Update cart"),
        ("delete", "Supprimer un panier", "Delete cart"),
    ],
}

ROLE_CODES = {
    "CASHIER": ["carts.view", "carts.update", "carts.delete"],
    "ADMIN": ["carts.view", "carts.update", "carts.delete"],
}


def add_permissions(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")
    RolePermission = apps.get_model("permissions", "RolePermission")

    perm_by_code = {}
    for module, entries in NEW_PERMISSIONS.items():
        for action, label_fr, label_en in entries:
            code = f"{module}.{action}"
            perm, _ = Permission.objects.get_or_create(
                code=code,
                defaults={
                    "module": module,
                    "name": {"fr": label_fr, "en": label_en},
                    "description": {},
                },
            )
            perm_by_code[code] = perm

    for role_code, codes in ROLE_CODES.items():
        role = Role.objects.filter(
            tenant__isnull=True, code=role_code, is_system=True
        ).first()
        if role is None:
            continue
        for code in codes:
            perm = perm_by_code.get(code)
            if perm:
                RolePermission.objects.get_or_create(role=role, permission=perm)


def remove_permissions(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    RolePermission = apps.get_model("permissions", "RolePermission")

    codes = [
        f"{module}.{action}"
        for module, entries in NEW_PERMISSIONS.items()
        for action, _, _ in entries
    ]
    RolePermission.objects.filter(permission__code__in=codes).delete()
    Permission.objects.filter(code__in=codes).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("permissions", "0005_add_manage_plans_permission"),
    ]
    operations = [
        migrations.RunPython(add_permissions, reverse_code=remove_permissions),
    ]