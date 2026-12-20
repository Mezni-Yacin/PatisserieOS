"""Serializers Invoice."""

from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.branches.models import Branch
from apps.orders.models import Order
from apps.pos.models import POSSale
from apps.subscriptions.models import Subscription

from .models import Invoice


# ---------------------------------------------------------------------------
# Helper : conversion DjangoValidationError → dict DRF
# ---------------------------------------------------------------------------
def format_model_error(exc: DjangoValidationError) -> dict:
    """Convertit une ValidationError Django en dict exploitable par DRF."""
    if hasattr(exc, "message_dict"):
        return exc.message_dict
    if hasattr(exc, "messages"):
        return {"non_field_errors": exc.messages}
    return {"non_field_errors": [str(exc)]}


# ---------------------------------------------------------------------------
# Champs FK scoped — pattern habituel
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
TenantScopedOrderField = _make_scoped_field(lambda: Order.objects)
TenantScopedPOSSaleField = _make_scoped_field(lambda: POSSale.objects)
TenantScopedSubscriptionField = _make_scoped_field(lambda: Subscription.objects)
# Self-FK : Invoice est défini par import au-dessus → OK
TenantScopedInvoiceField = _make_scoped_field(lambda: Invoice.objects)


# ---------------------------------------------------------------------------
# Invoice — lecture (list)
# ---------------------------------------------------------------------------
class InvoiceListSerializer(serializers.ModelSerializer):
    branch = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    order = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    pos_sale = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    subscription = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    original_invoice = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )

    class Meta:
        model = Invoice
        fields = (
            "id", "invoice_number", "invoice_type", "status",
            "branch", "order", "pos_sale", "subscription", "original_invoice",
            "customer_name", "total_ttc",
            "issued_at", "cancelled_at",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Invoice — CRUD
# ---------------------------------------------------------------------------
class InvoiceSerializer(serializers.ModelSerializer):
    """
    Facture (créée en DRAFT, puis émise / annulée via actions).

    - `tenant` : read_only (injecté depuis request.tenant)
    - `status`, `issued_at`, `cancelled_at`, `cancelled_reason` : read_only
      → transitions via `/issue/` et `/cancel/`
    - `pdf_file` : read_only (généré par job)
    - `invoice_number` : writable, unique par tenant (validé ici car
      la `UniqueConstraint` n'est pas détectée auto par DRF)
    - `total_ttc` : validé en `validate()` (arithmétique HT + TVA + Timbre)
    - `original_invoice` : FK scoped (self-FK) — requis pour `CREDIT_NOTE`
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    branch = TenantScopedBranchField(
        required=False, allow_null=True, default=None
    )
    order = TenantScopedOrderField(
        required=False, allow_null=True, default=None
    )
    pos_sale = TenantScopedPOSSaleField(
        required=False, allow_null=True, default=None
    )
    subscription = TenantScopedSubscriptionField(
        required=False, allow_null=True, default=None
    )
    original_invoice = TenantScopedInvoiceField(
        required=False, allow_null=True, default=None
    )

    class Meta:
        model = Invoice
        fields = (
            "id", "tenant", "invoice_number", "invoice_type", "status",
            "branch", "order", "pos_sale", "subscription", "original_invoice",
            "issuer_tax_id", "customer_name", "customer_tax_id",
            "customer_address",
            "subtotal_ht", "vat_amount", "fiscal_stamp_amount", "total_ttc",
            "vat_breakdown", "pdf_file",
            "issued_at", "cancelled_at", "cancelled_reason",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "tenant", "status",
            "pdf_file",
            "issued_at", "cancelled_at", "cancelled_reason",
            "created_at", "updated_at",
        )

    # ------------------------------------------------------------------ #
    # Validation des champs individuels
    # ------------------------------------------------------------------ #
    def validate_invoice_number(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError(
                "Le numéro de facture est obligatoire."
            )
        # FIX: contrainte (tenant, invoice_number) non détectée par DRF
        # (elle est dans Meta.constraints, pas Meta.unique_together).
        # Invoice.objects est déjà filtré par tenant (manager tenant-aware).
        qs = Invoice.objects.filter(invoice_number=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                "Ce numéro de facture existe déjà pour ce tenant."
            )
        return value

    # ------------------------------------------------------------------ #
    # Validation cross-field
    # ------------------------------------------------------------------ #
    def validate(self, attrs):
        instance = getattr(self, "instance", None)

        def get(field, default=None):
            if field in attrs:
                return attrs[field]
            if instance is not None:
                return getattr(instance, field, default)
            return default

        # --- Arithmétique TTC (redondant avec model.clean() mais
        #     message plus exploitable en DRF) ---
        subtotal = get("subtotal_ht")
        vat = get("vat_amount")
        stamp = get("fiscal_stamp_amount")
        total = get("total_ttc")

        if all(x is not None for x in (subtotal, vat, stamp, total)):
            expected = subtotal + vat + stamp
            if abs(total - expected) > Decimal("0.001"):
                raise serializers.ValidationError({
                    "total_ttc": (
                        f"Le total TTC ({total}) ne correspond pas à "
                        f"HT + TVA + Timbre ({expected})."
                    )
                })

        return attrs

    # ------------------------------------------------------------------ #
    # Création : force DRAFT + injecte tenant
    # ------------------------------------------------------------------ #
    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        validated_data["tenant"] = tenant

        # FIX: force DRAFT + reset des champs de cycle de vie.
        # La transition vers ISSUED passe par /issue/ (qui set issued_at).
        validated_data["status"] = Invoice.Status.DRAFT
        validated_data["issued_at"] = None
        validated_data["cancelled_at"] = None
        validated_data["cancelled_reason"] = ""

        try:
            return super().create(validated_data)
        except DjangoValidationError as e:
            # FIX: capture les erreurs de model.clean() (appelé dans save())
            # et les convertit en 400 DRF au lieu de 500.
            raise serializers.ValidationError(format_model_error(e))

    def update(self, instance, validated_data):
        try:
            return super().update(instance, validated_data)
        except DjangoValidationError as e:
            raise serializers.ValidationError(format_model_error(e))


# ---------------------------------------------------------------------------
# Actions input
# ---------------------------------------------------------------------------
class IssueInvoiceSerializer(serializers.Serializer):
    """Body de POST /invoices/{id}/issue/ (optionnel)."""

    issuer_tax_id = serializers.CharField(
        required=False,
        allow_blank=False,
        max_length=50,
    )


class CancelInvoiceSerializer(serializers.Serializer):
    """Body de POST /invoices/{id}/cancel/."""

    reason = serializers.CharField(
        required=True,
        allow_blank=False,
        max_length=1000,
        trim_whitespace=True,
    )