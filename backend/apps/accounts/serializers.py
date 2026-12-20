"""Serializers utilisateurs."""

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import User


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------
class UserReadSerializer(serializers.ModelSerializer):
    """Vue lecture seule — ne contient jamais le mot de passe."""

    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "full_name",
            "phone",
            "preferred_language",
            "avatar",
            "is_active",
            "is_staff",
            "is_superuser",
            "is_platform_admin",
            "is_verified",
            "last_login",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class UserListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "full_name",
            "phone",
            "is_active",
            "is_verified",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Création
# ---------------------------------------------------------------------------
class UserCreateSerializer(serializers.ModelSerializer):
    """
    Création d'un utilisateur.

    Le mot de passe est obligatoire et validé par les règles Django
    (`AUTH_PASSWORD_VALIDATORS`). Les flags d'administration sont
    ignorés : un user créé via API ne peut jamais être superuser ni
    platform_admin (protection contre l'élévation de privilèges).
    """

    password = serializers.CharField(
        write_only=True,
        required=True,
        style={"input_type": "password"},
    )

    class Meta:
        model = User
        fields = (
            "email",
            "first_name",
            "last_name",
            "phone",
            "password",
            "preferred_language",
        )

    def validate_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def validate_email(self, value):
        return value.lower().strip()

    def create(self, validated_data):
        password = validated_data.pop("password")
        # Force les flags sécurité — jamais depuis l'API publique
        validated_data["is_staff"] = False
        validated_data["is_superuser"] = False
        validated_data["is_platform_admin"] = False
        validated_data["is_verified"] = False
        return User.objects.create_user(password=password, **validated_data)


# ---------------------------------------------------------------------------
# Mise à jour
# ---------------------------------------------------------------------------
class UserUpdateSerializer(serializers.ModelSerializer):
    """
    Mise à jour d'un utilisateur.

    - L'email n'est PAS modifiable (identifiant unique, sert au login).
    - Les flags `is_staff` / `is_superuser` / `is_platform_admin`
      ne sont pas modifiables via cette API (seulement via admin Django
      ou une action dédiée réservée au superuser).
    """

    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "phone",
            "preferred_language",
            "avatar",
            "is_active",
            "is_verified",
        )


# ---------------------------------------------------------------------------
# Changement de mot de passe
# ---------------------------------------------------------------------------
class ChangePasswordSerializer(serializers.Serializer):
    """
    Changement de mot de passe.

    - `old_password` obligatoire si l'utilisateur change SON mot de passe.
    - Un admin (permission `accounts.change_password`) peut changer le
      mot de passe d'un autre user sans fournir `old_password`.
    """

    old_password = serializers.CharField(
        write_only=True,
        required=False,
        style={"input_type": "password"},
    )
    new_password = serializers.CharField(
        write_only=True,
        required=True,
        style={"input_type": "password"},
    )

    def validate_new_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value