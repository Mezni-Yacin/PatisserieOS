"""Serializers Coupon et CouponRedemption."""

from rest_framework import serializers

from apps.customers.models import Customer
from apps.orders.models import Order
from apps.promotions.models import Promotion

from .models import Coupon


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped (FIX bug UUID déjà rencontré sur production/promotions)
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


TenantScopedPromotionField = _make_scoped_field(lambda: Promotion.objects)
TenantScopedCustomerField = _make_scoped_field(lambda: Customer.objects)
TenantScopedOrderField = _make_scoped_field(lambda: Order.objects)


# ---------------------------------------------------------------------------
# Coupon — lecture (list)
# ---------------------------------------------------------------------------
class CouponListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listings."""

    is_currently_active = serializers.BooleanField(read_only=True)
    is_exhausted = serializers.BooleanField(read_only=True)
    promotion = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )

    class Meta:
        model = Coupon
        fields = (
            "id", "code", "promotion",
            "discount_type", "discount_value", "min_order_amount",
            "max_discount_amount",
            "max_uses", "max_uses_per_customer", "used_count",
            "starts_at", "ends_at",
            "is_active", "is_currently_active", "is_exhausted",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Coupon — CRUD
# ---------------------------------------------------------------------------
class CouponSerializer(serializers.ModelSerializer):
    """
    Coupon.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `code` : CharField explicite (bypass `RegexValidator` côté DRF ;
      le modèle uppercase dans `save()` puis `full_clean()` revalide)
    - `promotion` : FK scoped, nullable
    - `used_count` : read_only (incrémenté par `CouponService.redeem()`)
    - Les contraintes (`ends_at > starts_at`, `percentage <= 100`,
      `fixed_amount <= min_order_amount`, `max_discount_amount` réservé
      au pourcentage, `used_count <= max_uses`) sont validées par le
      modèle via `full_clean()` dans `save()`.
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    # FIX: déclaré explicitement pour bypasser le RegexValidator initial
    code = serializers.CharField(max_length=40)
    promotion = TenantScopedPromotionField(
        required=False, allow_null=True, default=None,
    )
    used_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Coupon
        fields = (
            "id", "tenant", "code", "promotion",
            "discount_type", "discount_value", "min_order_amount",
            "max_discount_amount",
            "max_uses", "max_uses_per_customer", "used_count",
            "starts_at", "ends_at",
            "is_active",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "used_count", "created_at", "updated_at")
        # FIX: pas d'allow_blank sur les champs non-texte. `max_discount_amount`
        # et `max_uses` sont déjà nullables via le modèle → DRF auto-gère.
        extra_kwargs = {
            "max_discount_amount": {"required": False, "allow_null": True},
            "max_uses": {"required": False, "allow_null": True},
        }

    # ------------------------------------------------------------------ #
    # Validation
    # ------------------------------------------------------------------ #
    def validate_code(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Le code est obligatoire.")
        return value

    # ------------------------------------------------------------------ #
    # Création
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