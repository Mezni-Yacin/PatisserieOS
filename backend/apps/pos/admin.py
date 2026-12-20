"""Admin : ventes POS."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import POSSale, POSSaleItem


class POSSaleItemInline(admin.TabularInline):
    model = POSSaleItem
    extra = 0
    fields = (
        "product",
        "variant",
        "quantity",
        "unit_price",
        "tax_rate",
        "line_total",
    )
    autocomplete_fields = ("product", "variant")
    readonly_fields = ("line_total",)


@admin.register(POSSale)
class POSSaleAdmin(admin.ModelAdmin):
    list_display = (
        "sale_number",
        "cashier",
        "cash_session",
        "status_badge",
        "payment_method",
        "grand_total",
        "amount_tendered",
        "change_due",
        "created_at",
    )
    list_filter = (
        "status",
        "payment_method",
        "branch",
        "created_at",
    )
    search_fields = ("sale_number", "cashier__email", "customer__phone")
    readonly_fields = (
        "id",
        "tenant",
        "idempotency_key",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("cash_session", "cashier", "customer")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    inlines = [POSSaleItemInline]
    list_select_related = ("cashier", "cash_session", "customer")

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "id",
                    "tenant",
                    "sale_number",
                    "cashier",
                    "cash_session",
                    "customer",
                )
            },
        ),
        (
            _("Statut & paiement"),
            {
                "fields": (
                    "status",
                    "payment_method",
                    "amount_tendered",
                    "change_due",
                )
            },
        ),
        (
            _("Montants"),
            {
                "fields": (
                    "subtotal",
                    "discount_total",
                    "tax_total",
                    "grand_total",
                )
            },
        ),
        (
            _("Ticket"),
            {"fields": ("receipt_printed",)},
        ),
        (
            _("Idempotence"),
            {"classes": ("collapse",), "fields": ("idempotency_key",)},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Statut"), ordering="status")
    def status_badge(self, obj):
        colors = {
            "completed": "#10b981",
            "voided": "#ef4444",
            "refunded": "#6b7280",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )


@admin.register(POSSaleItem)
class POSSaleItemAdmin(admin.ModelAdmin):
    list_display = (
        "pos_sale",
        "product",
        "variant",
        "quantity",
        "unit_price",
        "line_total",
        "tax_rate",
    )
    list_filter = ("tax_rate",)
    search_fields = ("pos_sale__sale_number", "product__slug", "variant__sku")
    readonly_fields = (
        "id",
        "tenant",
        "product_name_snapshot",
        "line_total",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("pos_sale", "product", "variant")
    ordering = ("-created_at",)