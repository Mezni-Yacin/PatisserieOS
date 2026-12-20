"""Serializers Cart, CartItem."""

import uuid
from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from apps.branches.models import Branch
from apps.customers.models import Customer
from apps.product_variants.models import ProductVariant
from apps.products.models import Product

from .models import Cart, CartItem


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped
# ---------------------------------------------------------------------------
def _make_scoped_field(model_getter):
    class TenantScopedField(serializers.PrimaryKeyRelatedField):
        def __init__(self, **kwargs):
            kwargs.setdefault("queryset", model_getter().none())
            super().__init__(**kwargs)
        def get_queryset(self):
            return model_getter().all()
    return TenantScopedField


TenantScopedBranchField = _make_scoped_field(lambda: Branch.objects)
TenantScopedCustomerField = _make_scoped_field(lambda: Customer.objects)
TenantScopedProductField = _make_scoped_field(lambda: Product.objects)
TenantScopedVariantField = _make_scoped_field(lambda: ProductVariant.objects)


class TenantScopedCouponField(serializers.PrimaryKeyRelatedField):
    def __init__(self, **kwargs):
        from apps.coupons.models import Coupon
        kwargs.setdefault("queryset", Coupon.objects.none())
        super().__init__(**kwargs)
    def get_queryset(self):
        from apps.coupons.models import Coupon
        return Coupon.objects.all()


class TenantScopedCartField(serializers.PrimaryKeyRelatedField):
    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Cart.objects.none())
        super().__init__(**kwargs)
    def get_queryset(self):
        return Cart.objects.all()


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------
class CartListSerializer(serializers.ModelSerializer):
    customer_email = serializers.CharField(
        source="customer.email", read_only=True, default=""
    )
    items_count = serializers.IntegerField(source="items.count", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)

    class Meta:
        model = Cart
        fields = (
            "id",
            "branch",
            "branch_code",
            "customer",
            "customer_email",
            "session_key",
            "items_count",
            "expires_at",
            "created_at",
        )
        read_only_fields = fields


class CartSerializer(serializers.ModelSerializer):
    """
    Panier complet (avec items nested).

    - `tenant` : read_only
    - `branch` : writable + obligatoire (tenant-scoped)
    - `customer` : writable + optionnel (tenant-scoped, auto-link si user a un profil Customer)
    - `coupon` : writable + optionnel (tenant-scoped)
    - `session_key` : auto-généré si absent et pas de customer
    - `expires_at` : +24h par défaut
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    branch = TenantScopedBranchField(required=True)
    customer = TenantScopedCustomerField(required=False, allow_null=True)
    coupon = TenantScopedCouponField(required=False, allow_null=True)
    items = serializers.SerializerMethodField()

    class Meta:
        model = Cart
        fields = (
            "id",
            "tenant",
            "branch",
            "customer",
            "session_key",
            "coupon",
            "notes",
            "expires_at",
            "items",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        extra_kwargs = {
            "session_key": {"required": False, "allow_blank": True},
            "notes": {"required": False, "allow_blank": True},
            "expires_at": {"required": False, "allow_null": True},
        }

    def get_items(self, obj):
        # Lazy import pour éviter la circularité
        return CartItemListSerializer(obj.items.all(), many=True).data

    def validate(self, attrs):
        request = self.context.get("request")
        user = request.user if request else None
        tenant = getattr(request, "tenant", None) if request else None

        # Auto-link customer si user a un profil Customer dans ce tenant
        if not attrs.get("customer") and user and user.is_authenticated and tenant:
            customer = user.customer_profiles.filter(tenant_id=tenant.id).first()
            if customer:
                attrs["customer"] = customer

        # Au moins un propriétaire (sinon, session_key auto-généré)
        if not attrs.get("customer") and not attrs.get("session_key"):
            attrs["session_key"] = f"guest-{uuid.uuid4().hex}"

        # Expiration par défaut : +24h
        if not attrs.get("expires_at"):
            attrs["expires_at"] = timezone.now() + timedelta(hours=24)
        elif attrs["expires_at"] <= timezone.now():
            raise serializers.ValidationError(
                {"expires_at": "L'expiration doit être dans le futur."}
            )

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return Cart.objects.create(tenant=tenant, **validated_data)


# ---------------------------------------------------------------------------
# CartItem
# ---------------------------------------------------------------------------
class CartItemListSerializer(serializers.ModelSerializer):
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    variant_sku = serializers.CharField(
        source="variant.sku", read_only=True, default=None
    )

    class Meta:
        model = CartItem
        fields = (
            "id",
            "product",
            "product_slug",
            "variant",
            "variant_sku",
            "quantity",
            "unit_price_snapshot",
            "created_at",
        )
        read_only_fields = fields


class CartItemSerializer(serializers.ModelSerializer):
    """
    Ligne de panier.

    - `tenant`   : read_only
    - `cart`     : writable + obligatoire (tenant-scoped)
    - `product`  : writable + obligatoire (tenant-scoped)
    - `variant`  : writable + optionnel (tenant-scoped, doit appartenir au produit)
    - `unit_price_snapshot` : auto-computé si absent
    - Incrément automatique si (cart, product, variant) existe déjà
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    cart = TenantScopedCartField(required=True)
    product = TenantScopedProductField(required=True)
    variant = TenantScopedVariantField(required=False,allow_null=True,default=None,)

    class Meta:
        model = CartItem
        fields = (
            "id",
            "tenant",
            "cart",
            "product",
            "variant",
            "quantity",
            "customization_selections",
            "custom_message",
            "custom_image",
            "unit_price_snapshot",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        extra_kwargs = {
            "customization_selections": {"required": False},
            "custom_message": {"required": False, "allow_blank": True},
            "custom_image": {"required": False, "allow_null": True},
            "unit_price_snapshot": {"required": False},
        }

    def validate_customization_selections(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError("Doit être une liste.")
        return value

    def validate(self, attrs):
        product = attrs.get("product") or getattr(self.instance, "product", None)
        variant = attrs.get("variant", getattr(self.instance, "variant", None))

        # Variante doit appartenir au produit
        if variant and product and variant.product_id != product.pk:
            raise serializers.ValidationError(
                {"variant": "La variante n'appartient pas à ce produit."}
            )

        # custom_image réservé aux CUSTOM_CAKE
        custom_image = attrs.get(
            "custom_image", getattr(self.instance, "custom_image", None)
        )
        if custom_image and product and product.product_type != "custom_cake":
            raise serializers.ValidationError(
                {"custom_image": "Réservé aux gâteaux personnalisables."}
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

        # Auto-compute unit_price_snapshot
        price = validated_data.get("unit_price_snapshot")
        if not price or price == 0:
            variant = validated_data.get("variant")
            product = validated_data["product"]
            validated_data["unit_price_snapshot"] = (
                variant.price if variant else product.base_price
            )

        # Incrémenter la quantité si (cart, product, variant) existe déjà
        cart = validated_data["cart"]
        product_obj = validated_data["product"]
        variant_obj = validated_data.get("variant")
        quantity = validated_data.get("quantity", 1)

        existing = CartItem.unscoped_objects.filter(
            cart=cart, product=product_obj, variant=variant_obj
        ).first()

        if existing:
            existing.quantity += quantity
            existing.save(update_fields=["quantity", "updated_at"])
            return existing

        return CartItem.objects.create(**validated_data)