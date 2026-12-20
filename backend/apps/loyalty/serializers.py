"""Serializers Loyalty : Program, Account, Transaction."""

from rest_framework import serializers

from apps.customers.models import Customer
from apps.orders.models import Order
from apps.pos.models import POSSale

from .models import LoyaltyAccount, LoyaltyProgram, LoyaltyTransaction


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped — même pattern que production/promotions/coupons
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


TenantScopedCustomerField = _make_scoped_field(lambda: Customer.objects)
TenantScopedOrderField = _make_scoped_field(lambda: Order.objects)
TenantScopedPOSSaleField = _make_scoped_field(lambda: POSSale.objects)


# ---------------------------------------------------------------------------
# LoyaltyProgram
# ---------------------------------------------------------------------------
class LoyaltyProgramListSerializer(serializers.ModelSerializer):
    class Meta:
        model = LoyaltyProgram
        fields = (
            "id", "name", "points_per_tnd", "tnd_per_point",
            "min_redeem_points", "is_active", "created_at",
        )
        read_only_fields = fields


class LoyaltyProgramSerializer(serializers.ModelSerializer):
    """
    Programme de fidélité du tenant.

    Un seul programme par tenant (contrainte `unique_loyalty_prog_per_tenant`).
    Les contraintes métier (name non vide, taux > 0) sont validées par
    `full_clean()` dans `save()`.
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )

    class Meta:
        model = LoyaltyProgram
        fields = (
            "id", "tenant", "name",
            "points_per_tnd", "tnd_per_point",
            "min_redeem_points", "is_active",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_name(self, value):
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError(
                "Le nom doit contenir au moins une langue."
            )
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        validated_data["tenant"] = tenant
        return super().create(validated_data)


# ---------------------------------------------------------------------------
# LoyaltyAccount
# ---------------------------------------------------------------------------
class LoyaltyAccountListSerializer(serializers.ModelSerializer):
    customer_email = serializers.EmailField(
        source="customer.email", read_only=True
    )
    customer_name = serializers.SerializerMethodField()

    class Meta:
        model = LoyaltyAccount
        fields = (
            "id", "customer", "customer_email", "customer_name",
            "points_balance", "lifetime_points", "tier",
            "created_at",
        )
        read_only_fields = fields

    def get_customer_name(self, obj):
        first = getattr(obj.customer, "first_name", "") or ""
        last = getattr(obj.customer, "last_name", "") or ""
        return f"{first} {last}".strip()


class LoyaltyAccountSerializer(serializers.ModelSerializer):
    """
    Compte de fidélité (lecture seule).
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    # FIX: read_only → pas de queryset (DRF interdit queryset + read_only).
    # On utilise donc un PrimaryKeyRelatedField nu, comme dans
    # ProductionTaskListSerializer.
    customer = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )

    class Meta:
        model = LoyaltyAccount
        fields = (
            "id", "tenant", "customer",
            "points_balance", "lifetime_points", "tier",
            "created_at", "updated_at",
        )
        read_only_fields = fields


class RedeemPointsSerializer(serializers.Serializer):
    """Body de POST /loyalty-accounts/{id}/redeem/."""

    points = serializers.IntegerField(min_value=1)
    description = serializers.CharField(
        required=False, allow_blank=True, max_length=255, default=""
    )


# ---------------------------------------------------------------------------
# LoyaltyTransaction
# ---------------------------------------------------------------------------
class LoyaltyTransactionListSerializer(serializers.ModelSerializer):
    account_customer_email = serializers.EmailField(
        source="account.customer.email", read_only=True
    )
    order_number = serializers.CharField(
        source="order.order_number", read_only=True, default=None
    )

    class Meta:
        model = LoyaltyTransaction
        fields = (
            "id", "account", "account_customer_email",
            "transaction_type", "points_delta", "balance_after",
            "order", "order_number", "pos_sale",
            "description", "created_at",
        )
        read_only_fields = fields


class LoyaltyTransactionSerializer(serializers.ModelSerializer):
    """
    Transaction de fidélité (lecture seule).

    Toute écriture passe par `LoyaltyService._record_transaction()`
    (transaction atomique + `select_for_update()` + `F+1`).
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    account = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    order = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    pos_sale = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )

    class Meta:
        model = LoyaltyTransaction
        fields = (
            "id", "tenant", "account", "transaction_type",
            "points_delta", "balance_after",
            "order", "pos_sale", "description",
            "created_at", "updated_at",
        )
        read_only_fields = fields