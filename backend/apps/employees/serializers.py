"""Serializers Employee."""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.branches.models import Branch

from .models import Employee

User = get_user_model()


# ---------------------------------------------------------------------------
# Champ FK tenant-scoped vers Branch
# ---------------------------------------------------------------------------
class TenantScopedBranchField(serializers.PrimaryKeyRelatedField):
    """
    Champ FK vers Branch ré-évalué à chaque validation (tenant-scopé).

    ⚠️ `PrimaryKeyRelatedField(queryset=Branch.objects.all())` évalué
    au chargement du module retourne `qs.none()` (hors contexte tenant).
    On surcharge `get_queryset()` pour relire au moment de la requête.
    """

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Branch.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Branch.objects.all()


# ---------------------------------------------------------------------------
# Listes
# ---------------------------------------------------------------------------
class EmployeeListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    user_email = serializers.CharField(source="user.email", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True, default=None)

    class Meta:
        model = Employee
        fields = (
            "id",
            "employee_code",
            "user",
            "user_email",
            "job_title",
            "branch",
            "branch_code",
            "status",
            "hire_date",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Détail
# ---------------------------------------------------------------------------
class EmployeeSerializer(serializers.ModelSerializer):
    """
    Profil RH complet.

    - `tenant`      : read_only (injecté depuis request.tenant)
    - `user`        : writable (FK vers User, non tenant-aware)
    - `branch`      : writable + optionnel (FK vers Branch, tenant-scoped)
    - `pos_pin_hash`: JAMAIS exposé (sécurité)
    - `pos_pin`     : write-only, 4-6 chiffres (hashé dans create/update)
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    branch = TenantScopedBranchField(required=False, allow_null=True)
    pos_pin = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        min_length=4,
        max_length=6,
        style={"input_type": "password"},
    )
    user_email = serializers.CharField(source="user.email", read_only=True)
    user_full_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Employee
        fields = (
            "id",
            "tenant",
            "user",
            "user_email",
            "user_full_name",
            "branch",
            "employee_code",
            "job_title",
            "hire_date",
            "monthly_salary",
            "pos_pin",
            "status",
            "notes",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_pos_pin(self, value):
        """Le PIN doit être 4-6 chiffres."""
        if value and (not value.isdigit() or not (4 <= len(value) <= 6)):
            raise serializers.ValidationError(
                "Le PIN doit être composé de 4 à 6 chiffres."
            )
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )

        pos_pin = validated_data.pop("pos_pin", None)
        employee = Employee(tenant=tenant, **validated_data)
        if pos_pin:
            employee.set_pos_pin(pos_pin)
        employee.save()
        return employee

    def update(self, instance, validated_data):
        pos_pin = validated_data.pop("pos_pin", None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if pos_pin:
            instance.set_pos_pin(pos_pin)

        instance.save()
        return instance


# ---------------------------------------------------------------------------
# Actions dédiées
# ---------------------------------------------------------------------------
class SetPinSerializer(serializers.Serializer):
    """Body de POST /employees/{id}/set-pin/."""
    pin = serializers.CharField(min_length=4, max_length=6, style={"input_type": "password"})

    def validate_pin(self, value):
        if not value.isdigit():
            raise serializers.ValidationError("Le PIN doit être composé de chiffres uniquement.")
        return value


class VerifyPinSerializer(serializers.Serializer):
    """Body de POST /employees/{id}/verify-pin/."""
    pin = serializers.CharField(min_length=4, max_length=6, style={"input_type": "password"})