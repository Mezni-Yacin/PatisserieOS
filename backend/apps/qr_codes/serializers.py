"""Serializers QRCode."""

from rest_framework import serializers

from apps.branches.models import Branch
from apps.products.models import Product

from .models import QRCode


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped — pattern identique aux modules précédents
# (pk_field=UUIDField() pour représenter les PK comme str dans resp.data)
# ---------------------------------------------------------------------------
def _make_scoped_field(model_getter):
    class ScopedField(serializers.PrimaryKeyRelatedField):
        def __init__(self, **kwargs):
            kwargs.setdefault("queryset", model_getter().none())
            kwargs.setdefault("pk_field", serializers.UUIDField())
            super().__init__(**kwargs)

        def get_queryset(self):
            return model_getter().all()

    return ScopedField


TenantScopedBranchField = _make_scoped_field(lambda: Branch.objects)
TenantScopedProductField = _make_scoped_field(lambda: Product.objects)


# ---------------------------------------------------------------------------
# QRCode — lecture (list)
# ---------------------------------------------------------------------------
class QRCodeListSerializer(serializers.ModelSerializer):
    branch = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    product = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )

    class Meta:
        model = QRCode
        fields = (
            "id", "code", "qr_type", "label",
            "table_number", "product", "branch",
            "target_url", "scan_count", "is_active",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# QRCode — CRUD
# ---------------------------------------------------------------------------
class QRCodeSerializer(serializers.ModelSerializer):
    """
    QR Code (menu, table ou produit).
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    code = serializers.CharField(max_length=80)
    branch = TenantScopedBranchField(
        required=False, allow_null=True, default=None
    )
    product = TenantScopedProductField(
        required=False, allow_null=True, default=None
    )
    # FIX: déclarer explicitement `table_number`.
    # Malgré `blank=True` côté modèle ET `extra_kwargs` avec
    # `required=False`, DRF le traite comme required (interaction avec le
    # UniqueConstraint conditionnel sur ce champ). Déclaration explicite
    # + `default=""` garantit :
    #   - `required=False` → absence dans le payload OK
    #   - `allow_blank=True` → chaîne vide OK
    #   - `default=""` → valeur vide transmise au modèle (cohérent avec
    #     `blank=True` sur le CharField modèle)
    table_number = serializers.CharField(
        max_length=20, required=False, allow_blank=True, default=""
    )

    class Meta:
        model = QRCode
        fields = (
            "id", "tenant", "code", "qr_type", "label",
            "table_number", "product", "branch",
            "target_url", "image",
            "scan_count", "is_active",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "scan_count", "created_at", "updated_at")
        # FIX: retirer `table_number` d'extra_kwargs (déclaré explicitement).
        # On garde `image` (fonctionnait).
        extra_kwargs = {
            "image": {"required": False, "allow_null": True},
        }

    # ------------------------------------------------------------------ #
    # Validation
    # ------------------------------------------------------------------ #
    def validate_code(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Le code est obligatoire.")
        return value

    def validate(self, attrs):
        instance = getattr(self, "instance", None)

        def get(field, default=None):
            if field in attrs:
                return attrs[field]
            if instance is not None:
                return getattr(instance, field, default)
            return default

        qr_type = get("qr_type")
        product = get("product")
        table_number = get("table_number")
        branch = get("branch")

        if qr_type == "product":
            if not product:
                raise serializers.ValidationError(
                    {"product": "Un QR de type 'product' doit référencer un produit."}
                )
            if table_number:
                raise serializers.ValidationError(
                    {"table_number": "Un QR de type 'product' ne doit pas avoir de numéro de table."}
                )

        elif qr_type == "table":
            if not table_number or not str(table_number).strip():
                raise serializers.ValidationError(
                    {"table_number": "Un QR de type 'table' doit avoir un numéro de table."}
                )
            if product:
                raise serializers.ValidationError(
                    {"product": "Un QR de type 'table' ne peut pas référencer un produit."}
                )
            if not branch:
                raise serializers.ValidationError(
                    {"branch": "Un QR de type 'table' doit être associé à une branche."}
                )

        elif qr_type == "menu":
            if product:
                raise serializers.ValidationError(
                    {"product": "Un QR de type 'menu' ne peut pas référencer un produit."}
                )
            if table_number:
                raise serializers.ValidationError(
                    {"table_number": "Un QR de type 'menu' ne doit pas avoir de numéro de table."}
                )

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        validated_data["tenant"] = tenant
        return super().create(validated_data)

    # ------------------------------------------------------------------ #
    # Création : injecte le tenant
    # ------------------------------------------------------------------ #
    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        validated_data["tenant"] = tenant
        return super().create(validated_data)