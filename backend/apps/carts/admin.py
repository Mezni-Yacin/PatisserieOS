"""Admin : paniers et lignes de panier."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Cart, CartItem


class CartItemInline(admin.TabularInline):
    model = CartItem
    extra = 0
    fields = (
        "product",
        "variant",
        "quantity",
        "unit_price_snapshot",
        "custom_message",
    )
    autocomplete_fields = ("product", "variant")
    readonly_fields = ("unit_price_snapshot",)


@admin.register(Cart)
class CartAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer",
        "session_key",
        "branch",
        "coupon",
        "expires_at",
        "created_at",
    )
    list_filter = ("branch", "expires_at")
    search_fields = ("customer__phone", "customer__email", "session_key")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("customer", "branch", "coupon")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    inlines = [CartItemInline]
    list_select_related = ("customer", "branch", "coupon")


@admin.register(CartItem)
class CartItemAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "cart",
        "product",
        "variant",
        "quantity",
        "unit_price_snapshot",
    )
    list_filter = ("product",)
    search_fields = ("cart__customer__phone", "product__slug", "variant__sku")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("cart", "product", "variant")
    ordering = ("-created_at",)