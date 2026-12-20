"""Serializers CashRegister et CashSession."""

from decimal import Decimal

from rest_framework import serializers

from apps.branches.models import Branch

from .models import CashRegister, CashSession


# ---------------------------------------------------------------------------
# Champ FK tenant-scoped vers Branch
# ---------------------------------------------------------------------------
class TenantScopedBranchField(serializers.PrimaryKeyRelatedField):
    """FK vers Branch, ré-évalué à chaque validation (tenant-scoped)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Branch.objects.none())
        super().__init__(**kwargs)

    def get_queryset(self):
        return Branch.objects.all()


# ---------------------------------------------------------------------------
# CashRegister
# ---------------------------------------------------------------------------
class CashRegisterListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    branch_code = serializers.CharField(source="branch.code", read_only=True)
    sessions_count = serializers.IntegerField(
        source="sessions.count", read_only=True
    )

    class Meta:
        model = CashRegister
        fields = (
            "id",
            "branch",
            "branch_code",
            "name",
            "code",
            "hardware_id",
            "is_active",
            "sessions_count",
            "created_at",
        )
        read_only_fields = fields


class CashRegisterSerializer(serializers.ModelSerializer):
    """
    Caisse complète.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `branch` : writable + obligatoire (tenant-scoped)
    - `code`   : writable, normalisé UPPER via validate_code
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    branch = TenantScopedBranchField(required=True)
    # FIX: bypass CASH_REGISTER_CODE_VALIDATOR du modèle (normalisé ici)
    code = serializers.CharField(max_length=30)
    # FIX: DRF quirk — hardware_id blank=True mais required par défaut
    hardware_id = serializers.CharField(
        max_length=100, required=False, allow_blank=True
    )

    class Meta:
        model = CashRegister
        fields = (
            "id",
            "tenant",
            "branch",
            "name",
            "code",
            "hardware_id",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_code(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Le code est obligatoire.")
        return value.upper().strip()

    def validate_name(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Le nom est obligatoire.")
        return value.strip()

    def validate_hardware_id(self, value):
        if value:
            return value.strip()
        return ""

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return CashRegister.objects.create(tenant=tenant, **validated_data)


# ---------------------------------------------------------------------------
# CashSession
# ---------------------------------------------------------------------------
class CashSessionListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    cash_register_code = serializers.CharField(
        source="cash_register.code", read_only=True
    )
    opened_by_email = serializers.CharField(
        source="opened_by.email", read_only=True
    )
    closed_by_email = serializers.CharField(
        source="closed_by.email", read_only=True, default=None
    )

    class Meta:
        model = CashSession
        fields = (
            "id",
            "cash_register",
            "cash_register_code",
            "branch",
            "opened_by",
            "opened_by_email",
            "closed_by",
            "closed_by_email",
            "status",
            "opening_balance",
            "actual_closing_balance",
            "difference_amount",
            "opened_at",
            "closed_at",
        )
        read_only_fields = fields


class CashSessionSerializer(serializers.ModelSerializer):
    """
    Session de caisse — 100 % read-only.

    Toute création/transition passe par :
      - `open-session` action (sur CashRegister) → crée une session OPEN
      - `close` action (sur CashSession) → clôture via `session.close()`
    """

    cash_register_code = serializers.CharField(
        source="cash_register.code", read_only=True
    )
    opened_by_email = serializers.CharField(
        source="opened_by.email", read_only=True
    )
    closed_by_email = serializers.CharField(
        source="closed_by.email", read_only=True, default=None
    )

    class Meta:
        model = CashSession
        fields = (
            "id",
            "tenant",
            "branch",
            "cash_register",
            "cash_register_code",
            "opened_by",
            "opened_by_email",
            "closed_by",
            "closed_by_email",
            "status",
            "opening_balance",
            "expected_closing_balance",
            "actual_closing_balance",
            "difference_amount",
            "opened_at",
            "closed_at",
            "notes",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Input serializers (actions)
# ---------------------------------------------------------------------------
class OpenSessionSerializer(serializers.Serializer):
    """Body de POST /cash-registers/{id}/open-session/."""

    opening_balance = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        required=False,
        default=Decimal("0.000"),
        min_value=Decimal("0.000"),
    )


class CloseSessionSerializer(serializers.Serializer):
    """Body de POST /cash-sessions/{id}/close/."""

    actual_closing_balance = serializers.DecimalField(
        max_digits=12, decimal_places=3, required=True
    )
    expected_closing_balance = serializers.DecimalField(
        max_digits=12, decimal_places=3, required=False, allow_null=True
    )
    notes = serializers.CharField(
        required=False, allow_blank=True, max_length=2000
    )

    def validate_actual_closing_balance(self, value):
        # Un solde négatif est possible (caisse déficitaire = signal),
        # on ne rejette pas.
        return value