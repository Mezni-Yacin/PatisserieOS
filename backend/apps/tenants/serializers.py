"""Serializers Tenant."""

from rest_framework import serializers

from .models import Tenant


# Champs que le tenant lui-même peut modifier (safe list).
# Exclus : slug, custom_domain, status, trial_ends_at, is_active, default_currency.
SAFE_FIELDS_FOR_SELF = (
    "name",
    "legal_name",
    "tax_id",
    "commercial_register",
    "email",
    "phone",
    "default_language",
    "supported_languages",
    "default_vat_rate",
    "fiscal_stamp_amount",
    "settings",
)


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------
class TenantListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    class Meta:
        model = Tenant
        fields = (
            "id",
            "name",
            "slug",
            "status",
            "is_active",
            "trial_ends_at",
            "created_at",
        )
        read_only_fields = fields


class TenantReadSerializer(serializers.ModelSerializer):
    """Vue détaillée — 100 % read-only."""

    class Meta:
        model = Tenant
        fields = (
            "id",
            "name",
            "slug",
            "custom_domain",
            "legal_name",
            "tax_id",
            "commercial_register",
            "email",
            "phone",
            "status",
            "trial_ends_at",
            "is_active",
            "default_currency",
            "default_language",
            "supported_languages",
            "default_vat_rate",
            "fiscal_stamp_amount",
            "settings",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Écriture (platform_admin)
# ---------------------------------------------------------------------------
class TenantCreateSerializer(serializers.ModelSerializer):
    """Création d'un tenant (platform_admin uniquement)."""

    class Meta:
        model = Tenant
        fields = (
            "name",
            "slug",
            "custom_domain",
            "legal_name",
            "tax_id",
            "commercial_register",
            "email",
            "phone",
            "status",
            "trial_ends_at",
            "is_active",
            "default_currency",
            "default_language",
            "supported_languages",
            "default_vat_rate",
            "fiscal_stamp_amount",
            "settings",
        )

    def validate_slug(self, value):
        return value.lower().strip()

    def validate_custom_domain(self, value):
        if value is not None:
            value = value.strip().lower()
            if value == "":
                return None
        return value

    def validate_default_currency(self, value):
        if value:
            value = value.upper().strip()
        return value


class TenantUpdateSerializer(serializers.ModelSerializer):
    """Mise à jour complète (platform_admin)."""

    class Meta:
        model = Tenant
        fields = (
            "name",
            "slug",
            "custom_domain",
            "legal_name",
            "tax_id",
            "commercial_register",
            "email",
            "phone",
            "status",
            "trial_ends_at",
            "is_active",
            "default_currency",
            "default_language",
            "supported_languages",
            "default_vat_rate",
            "fiscal_stamp_amount",
            "settings",
        )

    def validate_slug(self, value):
        return value.lower().strip()

    def validate_custom_domain(self, value):
        if value is not None:
            value = value.strip().lower()
            if value == "":
                return None
        return value

    def validate_default_currency(self, value):
        if value:
            value = value.upper().strip()
        return value


# ---------------------------------------------------------------------------
# Self-update (tenant lui-même)
# ---------------------------------------------------------------------------
class TenantSelfUpdateSerializer(serializers.ModelSerializer):
    """
    Mise à jour par le tenant lui-même.

    Seuls les champs de `SAFE_FIELDS_FOR_SELF` sont modifiables.
    `slug`, `custom_domain`, `status`, `is_active`, `default_currency`
    sont exclus (réservés au platform_admin).
    """

    class Meta:
        model = Tenant
        fields = SAFE_FIELDS_FOR_SELF

    def validate_email(self, value):
        if value:
            value = value.lower().strip()
        return value