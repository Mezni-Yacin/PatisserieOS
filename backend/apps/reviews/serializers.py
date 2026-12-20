"""Serializers Review."""

from django.utils import timezone
from rest_framework import serializers

from apps.customers.models import Customer
from apps.orders.models import Order
from apps.products.models import Product

from .models import Review


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped — même pattern que les modules précédents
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
TenantScopedProductField = _make_scoped_field(lambda: Product.objects)
TenantScopedOrderField = _make_scoped_field(lambda: Order.objects)


# ---------------------------------------------------------------------------
# Review — lecture (list)
# ---------------------------------------------------------------------------
class ReviewListSerializer(serializers.ModelSerializer):
    customer_email = serializers.EmailField(
        source="customer.email", read_only=True
    )
    product_slug = serializers.CharField(
        source="product.slug", read_only=True, default=None
    )
    order_number = serializers.CharField(
        source="order.order_number", read_only=True, default=None
    )
    has_reply = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = (
            "id", "customer", "customer_email",
            "product", "product_slug",
            "order", "order_number",
            "rating", "is_approved", "is_verified_purchase",
            "has_reply", "created_at",
        )
        read_only_fields = fields

    def get_has_reply(self, obj):
        return bool(obj.reply)


# ---------------------------------------------------------------------------
# Review — CRUD
# ---------------------------------------------------------------------------
class ReviewSerializer(serializers.ModelSerializer):
    """
    Avis client.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `customer` : FK scoped requis
    - `product` / `order` : FK scoped optionnels, mais au moins un requis
      (`review_has_target` — validé par `full_clean()` dans `save()`)
    - `replied_at` : read_only — auto-géré selon la présence de `reply`
      (voir `_apply_reply_timestamp`) pour respecter
      `review_reply_has_replied_at`.
    - `is_verified_purchase=True` sans `order` → 400 (via
      `review_verified_requires_order`).
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    customer = TenantScopedCustomerField()
    product = TenantScopedProductField(
        required=False, allow_null=True, default=None
    )
    order = TenantScopedOrderField(
        required=False, allow_null=True, default=None
    )

    class Meta:
        model = Review
        fields = (
            "id", "tenant", "customer",
            "product", "order",
            "rating", "comment",
            "is_verified_purchase", "is_approved",
            "reply", "replied_at",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "replied_at", "created_at", "updated_at")
        extra_kwargs = {
            "comment": {"required": False, "allow_blank": True},
            "reply": {"required": False, "allow_blank": True},
        }

    # ------------------------------------------------------------------ #
    # Validation
    # ------------------------------------------------------------------ #
    def validate_rating(self, value):
        if not (1 <= value <= 5):
            raise serializers.ValidationError(
                "La note doit être comprise entre 1 et 5."
            )
        return value

    # ------------------------------------------------------------------ #
    # Auto-gestion de replied_at selon reply
    # ------------------------------------------------------------------ #
    def _apply_reply_timestamp(self, validated_data, instance=None):
        """
        Maintient la cohérence reply ↔ replied_at (CheckConstraint).

        - reply non vide + replied_at absent → replied_at = now()
        - reply non vide + replied_at déjà set (édition) → on préserve
        - reply vide → replied_at = None
        """
        if "reply" not in validated_data:
            return
        new_reply = validated_data["reply"]
        if new_reply:
            if instance is None or not instance.replied_at:
                validated_data["replied_at"] = timezone.now()
        else:
            validated_data["replied_at"] = None

    # ------------------------------------------------------------------ #
    # Création / mise à jour
    # ------------------------------------------------------------------ #
    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        validated_data["tenant"] = tenant
        self._apply_reply_timestamp(validated_data, instance=None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        self._apply_reply_timestamp(validated_data, instance=instance)
        return super().update(instance, validated_data)


# ---------------------------------------------------------------------------
# Actions input
# ---------------------------------------------------------------------------
class ReplyReviewSerializer(serializers.Serializer):
    """Body de POST /reviews/{id}/reply/."""

    reply = serializers.CharField(
        required=True,
        max_length=2000,
        allow_blank=False,
        trim_whitespace=True,
    )