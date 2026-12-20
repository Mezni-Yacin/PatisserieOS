"""Serializers POSSale et POSSaleItem."""

from rest_framework import serializers

from apps.cash_register.models import CashSession
from apps.customers.models import Customer
from apps.product_variants.models import ProductVariant
from apps.products.models import Product

from .models import POSSale, POSSaleItem


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped
# ---------------------------------------------------------------------------
def _make_scoped_field(model_getter):
    class ScopedField(serializers.PrimaryKeyRelatedField):
        def __init__(self, **kwargs):
            kwargs.setdefault("queryset", model_getter().none())
            super().__init__(**kwargs)
        def get_queryset(self):
            return model_getter().all()
    return ScopedField


TenantScopedSessionField = _make_scoped_field(lambda: CashSession.objects)
TenantScopedCustomerField = _make_scoped_field(lambda: Customer.objects)
TenantScopedProductField = _make_scoped_field(lambda: Product.objects)
TenantScopedVariantField = _make_scoped_field(lambda: ProductVariant.objects)


class TenantScopedSaleField(serializers.PrimaryKeyRelatedField):
    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", POSSale.objects.none())
        super().__init__(**kwargs)
    def get_queryset(self):
        return POSSale.objects.all()


# ---------------------------------------------------------------------------
# POSSaleItem (read-only)
# ---------------------------------------------------------------------------
class POSSaleItemListSerializer(serializers.ModelSerializer):
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    variant_sku = serializers.CharField(
        source="variant.sku", read_only=True, default=None
    )

    class Meta:
        model = POSSaleItem
        fields = (
            "id", "pos_sale", "product", "product_slug",
            "variant", "variant_sku", "quantity",
            "unit_price", "line_total", "created_at",
        )
        read_only_fields = fields


class POSSaleItemSerializer(serializers.ModelSerializer):
    """Ligne de vente POS — 100 % read-only."""

    product_slug = serializers.CharField(source="product.slug", read_only=True)
    variant_sku = serializers.CharField(
        source="variant.sku", read_only=True, default=None
    )
    sale_number = serializers.CharField(
        source="pos_sale.sale_number", read_only=True
    )

    class Meta:
        model = POSSaleItem
        fields = (
            "id", "tenant", "pos_sale", "sale_number",
            "product", "product_slug", "variant", "variant_sku",
            "product_name_snapshot", "quantity",
            "unit_price", "tax_rate", "line_total",
            "created_at", "updated_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# POSSale
# ---------------------------------------------------------------------------
class POSSaleListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    cashier_email = serializers.CharField(
        source="cashier.email", read_only=True
    )
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    session_code = serializers.CharField(
        source="cash_session.cash_register.code", read_only=True
    )
    items_count = serializers.IntegerField(source="items.count", read_only=True)

    class Meta:
        model = POSSale
        fields = (
            "id", "sale_number", "branch", "branch_code",
            "cash_session", "session_code",
            "cashier", "cashier_email", "customer",
            "status", "payment_method",
            "grand_total", "amount_tendered", "change_due",
            "items_count", "created_at",
        )
        read_only_fields = fields


class POSSaleSerializer(serializers.ModelSerializer):
    """Vente POS complète — 100 % read-only."""

    cashier_email = serializers.CharField(
        source="cashier.email", read_only=True
    )
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    session_code = serializers.CharField(
        source="cash_session.cash_register.code", read_only=True
    )
    items = POSSaleItemListSerializer(many=True, read_only=True)

    class Meta:
        model = POSSale
        fields = (
            "id", "tenant", "branch", "branch_code",
            "cash_session", "session_code",
            "cashier", "cashier_email", "customer",
            "sale_number", "status", "payment_method",
            "subtotal", "discount_total", "tax_total", "grand_total",
            "amount_tendered", "change_due",
            "receipt_printed", "idempotency_key",
            "items", "created_at", "updated_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Actions input
# ---------------------------------------------------------------------------
class VoidSaleSerializer(serializers.Serializer):
    """Body optionnel de POST /pos-sales/{id}/void/."""

    reason = serializers.CharField(
        required=True, min_length=1, max_length=1000
    )

    def validate_reason(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("La raison est obligatoire.")
        return value.strip()


class RefundSaleSerializer(serializers.Serializer):
    """Body optionnel de POST /pos-sales/{id}/refund/."""

    reason = serializers.CharField(
        required=False, allow_blank=True, max_length=1000
    )