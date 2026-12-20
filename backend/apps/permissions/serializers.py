"""Serializers RBAC — permissions, rôles, assignations, overrides."""

from django.db import transaction
from rest_framework import serializers

from apps.branches.models import Branch

from .models import (
    Permission,
    Role,
    RolePermission,
    UserPermissionOverride,
    UserRole,
)


# ---------------------------------------------------------------------------
# Permission
# ---------------------------------------------------------------------------
class PermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Permission
        fields = ("id", "code", "module", "name", "description", "created_at")
        read_only_fields = fields


class PermissionListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Permission
        fields = ("id", "code", "module", "name")
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Role
# ---------------------------------------------------------------------------
class RolePermissionReadSerializer(serializers.ModelSerializer):
    permission = PermissionListSerializer(read_only=True)

    class Meta:
        model = RolePermission
        fields = ("permission",)
        read_only_fields = fields


class RoleSerializer(serializers.ModelSerializer):
    """
    Rôle complet.

    `tenant` est en read_only : il est injecté depuis request.tenant dans
    create(), jamais accepté du client.
    """

    # read_only=True → DRF ne demande JAMAIS ce champ en input.
    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    permissions = PermissionListSerializer(many=True, read_only=True)
    permission_ids = serializers.ListField(
        child=serializers.UUIDField(),
        write_only=True,
        required=False,
    )

    class Meta:
        model = Role
        fields = (
            "id",
            "tenant",
            "code",
            "name",
            "description",
            "scope",
            "is_system",
            "permissions",
            "permission_ids",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "is_system", "created_at", "updated_at")

    def validate(self, attrs):
        attrs["is_system"] = False

        # Protège les rôles système en update
        if self.instance is not None and self.instance.is_system:
            raise serializers.ValidationError(
                {"is_system": "Un rôle système ne peut pas être modifié via l'API."}
            )

        return attrs

    def create(self, validated_data):
        # Injecte le tenant depuis le contexte (pas depuis le body)
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte — impossible de créer un rôle."}
            )

        permission_ids = validated_data.pop("permission_ids", [])
        with transaction.atomic():
            # NOTE: is_system=False est déjà dans validated_data via validate()
            role = Role.objects.create(
                tenant=tenant,
                **validated_data,
            )
            self._set_permissions(role, permission_ids)
        return role

    def update(self, instance, validated_data):
        permission_ids = validated_data.pop("permission_ids", None)
        with transaction.atomic():
            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            instance.save()
            if permission_ids is not None:
                self._set_permissions(instance, permission_ids)
        return instance

    @staticmethod
    def _set_permissions(role, permission_ids):
        RolePermission.objects.filter(role=role).delete()
        if not permission_ids:
            return
        perms = Permission.objects.filter(id__in=permission_ids)
        RolePermission.objects.bulk_create(
            [RolePermission(role=role, permission=p) for p in perms],
            ignore_conflicts=True,
        )


class RoleListSerializer(serializers.ModelSerializer):
    permissions_count = serializers.IntegerField(
        source="permissions.count", read_only=True
    )

    class Meta:
        model = Role
        fields = (
            "id", "tenant", "code", "name", "scope",
            "is_system", "permissions_count", "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# UserRole
# ---------------------------------------------------------------------------
class UserRoleSerializer(serializers.ModelSerializer):
    """
    Assignation d'un rôle à un utilisateur.

    `tenant`  : read_only (injecté depuis request.tenant)
    `branch`  : optionnel (default=None → DRF n'exige pas le champ)
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    # default=None → si absent, DRF utilise None sans crier "required".
    branch = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.all(),
        required=False,
        allow_null=True,
        default=None,
    )

    class Meta:
        model = UserRole
        fields = (
            "id",
            "user",
            "role",
            "tenant",
            "branch",
            "is_active",
            "assigned_by",
            "created_at",
        )
        read_only_fields = ("id", "assigned_by", "created_at")

    def validate(self, attrs):
        request = self.context.get("request")
        if request is not None and self.instance is None:
            tenant = getattr(request, "tenant", None)
            role = attrs.get("role")

            if tenant is not None and role is not None and role.tenant_id is not None:
                if role.tenant_id != tenant.id:
                    raise serializers.ValidationError(
                        {"role": "Le rôle appartient à un autre tenant."}
                    )

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte."}
            )

        # assigned_by = user courant
        user = getattr(request, "user", None) if request else None
        if user is not None and not user.is_anonymous:
            validated_data.setdefault("assigned_by", user)

        return UserRole.objects.create(tenant=tenant, **validated_data)


class UserRoleListSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    role_code = serializers.CharField(source="role.code", read_only=True)

    class Meta:
        model = UserRole
        fields = (
            "id", "user", "user_email", "role", "role_code",
            "tenant", "branch", "is_active", "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# UserPermissionOverride
# ---------------------------------------------------------------------------
class UserPermissionOverrideSerializer(serializers.ModelSerializer):
    """
    Surcharge granulaire ALLOW/DENY.

    `tenant`  : read_only (injecté depuis request.tenant)
    `branch`  : optionnel (default=None)
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    branch = serializers.PrimaryKeyRelatedField(
        queryset=Branch.objects.all(),
        required=False,
        allow_null=True,
        default=None,
    )

    class Meta:
        model = UserPermissionOverride
        fields = (
            "id",
            "user",
            "permission",
            "tenant",
            "branch",
            "effect",
            "created_at",
        )
        read_only_fields = ("id", "created_at")

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte."}
            )
        return UserPermissionOverride.objects.create(tenant=tenant, **validated_data)


class UserPermissionOverrideListSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True)
    permission_code = serializers.CharField(source="permission.code", read_only=True)

    class Meta:
        model = UserPermissionOverride
        fields = (
            "id", "user", "user_email", "permission", "permission_code",
            "tenant", "branch", "effect", "created_at",
        )
        read_only_fields = fields