"""Admin : lignes de commande."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import OrderItem


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = (
        "order",
        "product",
        "variant",
        "quantity",
        "unit_price",
        "customization_price",
        "line_total",
        "tax_rate",
    )
    list_filter = ("tax_rate",)
    search_fields = ("order__order_number", "product__slug", "variant__sku")
    readonly_fields = (
        "id",
        "tenant",
        "product_name_snapshot",
        "variant_name_snapshot",
        "line_total",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("order", "product", "variant")
    ordering = ("-created_at",)
    list_select_related = ("order", "product", "variant")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "order", "product", "variant")}),
        (
            _("Snapshots (immuables)"),
            {
                "fields": ("product_name_snapshot", "variant_name_snapshot"),
            },
        ),
        (
            _("Montants"),
            {
                "fields": (
                    "quantity",
                    "unit_price",
                    "customization_price",
                    "tax_rate",
                    "line_total",
                )
            },
        ),
        (
            _("Personnalisation"),
            {
                "fields": (
                    "customization_data",
                    "custom_message",
                    "custom_image",
                )
            },
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )