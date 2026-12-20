"""Serializers OrderItem — lecture seule uniquement.

Les OrderItems sont créés exclusivement par OrderService.create_from_cart().
Aucune écriture directe n'est exposée via l'API pour préserver
l'invariant comptable `Order.grand_total = Σ(line_total)`.
"""

from rest_framework import serializers

from .models import OrderItem


class OrderItemListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    product_slug = serializers.CharField(source="product.slug", read_only=True)
    variant_sku = serializers.CharField(
        source="variant.sku", read_only=True, default=None
    )
    order_number = serializers.CharField(source="order.order_number", read_only=True)

    class Meta:
        model = OrderItem
        fields = (
            "id",
            "order",
            "order_number",
            "product",
            "product_slug",
            "variant",
            "variant_sku",
            "quantity",
            "unit_price",
            "line_total",
            "created_at",
        )
        read_only_fields = fields


class OrderItemSerializer(serializers.ModelSerializer):
    """
    Ligne de commande complète — 100 % read-only.

    Tous les champs (y compris snapshots et personnalisation) sont
    exposés en lecture. Aucun write n'est autorisé.
    """

    product_slug = serializers.CharField(source="product.slug", read_only=True)
    variant_sku = serializers.CharField(
        source="variant.sku", read_only=True, default=None
    )
    order_number = serializers.CharField(source="order.order_number", read_only=True)

    class Meta:
        model = OrderItem
        fields = (
            "id",
            "order",
            "order_number",
            "product",
            "product_slug",
            "variant",
            "variant_sku",
            "product_name_snapshot",
            "variant_name_snapshot",
            "quantity",
            "unit_price",
            "customization_price",
            "tax_rate",
            "line_total",
            "customization_data",
            "custom_message",
            "custom_image",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields