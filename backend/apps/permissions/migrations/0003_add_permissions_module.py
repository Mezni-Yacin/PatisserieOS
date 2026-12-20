"""Ajoute les permissions de gestion des rôles et assignations (RBAC)."""

from django.db import migrations


NEW_PERMISSIONS = {
    "permissions": [
        ("view", "Voir les rôles et permissions", "View roles & permissions"),
        ("create", "Créer un rôle personnalisé", "Create custom role"),
        ("update", "Modifier un rôle personnalisé", "Update custom role"),
        ("delete", "Supprimer un rôle personnalisé", "Delete custom role"),
        ("assign", "Assigner un rôle ou un override", "Assign role or override"),
    ],
}

# Ces rôles système reçoivent les nouvelles permissions.
ROLE_CODES = {
    "SUPER_ADMIN": [
        "permissions.view",
        "permissions.create",
        "permissions.update",
        "permissions.delete",
        "permissions.assign",
    ],
    "BUSINESS_OWNER": [
        "permissions.view",
        "permissions.create",
        "permissions.update",
        "permissions.delete",
        "permissions.assign",
    ],
    "ADMIN": [
        "permissions.view",
        "permissions.create",
        "permissions.update",
        "permissions.assign",
    ],
}


def add_permissions(apps, schema_editor):
    Permission = apps.get_model("permissions", "Permission")
    Role = apps.get_model("permissions", "Role")
    RolePermission = apps.get_model("permissions", "RolePermission")

    # 1. Créer les permissions atomiques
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

    # 2. Lier aux rôles système
    for role_code, codes in ROLE_CODES.items():
        role = Role.objects.filter(tenant__isnull=True, code=role_code).first()
        if role is None:
            continue
        for code in codes:
            perm = perm_by_code.get(code)
            if perm is None:
                continue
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
        ("permissions", "0002_seed_roles_and_permissions"),
    ]

    operations = [
        migrations.RunPython(add_permissions, reverse_code=remove_permissions),
    ]