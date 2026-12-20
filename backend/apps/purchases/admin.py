"""Admin : achats fournisseurs (bons de commande + réception)."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Purchase, PurchaseItem


class PurchaseItemInline(admin.TabularInline):
    model = PurchaseItem
    extra = 0
    fields = (
        "ingredient",
        "quantity_ordered",
        "quantity_received",
        "unit_cost",
        "total_cost",
        "lot_number",
        "expiry_date",
    )
    autocomplete_fields = ("ingredient",)
    readonly_fields = ("total_cost",)


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = (
        "purchase_number",
        "supplier",
        "branch",
        "status_badge",
        "order_date",
        "expected_date",
        "received_date",
        "total_amount",
    )
    list_filter = (
        "status",
        "supplier",
        "branch",
        "order_date",
    )
    search_fields = (
        "purchase_number",
        "supplier__name",
        "notes",
    )
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("supplier", "branch", "created_by")
    ordering = ("-created_at",)
    date_hierarchy = "order_date"
    inlines = [PurchaseItemInline]
    list_select_related = ("supplier", "branch", "created_by")

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "id",
                    "tenant",
                    "purchase_number",
                    "supplier",
                    "branch",
                )
            },
        ),
        (
            _("Dates"),
            {"fields": ("order_date", "expected_date", "received_date")},
        ),
        (
            _("Montants"),
            {
                "fields": (
                    "subtotal",
                    "tax_total",
                    "total_amount",
                )
            },
        ),
        (
            _("Statut"),
            {"fields": ("status",)},
        ),
        (
            _("Notes"),
            {"fields": ("notes",)},
        ),
        (
            _("Créé par"),
            {"fields": ("created_by",)},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Statut"), ordering="status")
    def status_badge(self, obj):
        colors = {
            "draft": "#6b7280",
            "ordered": "#3b82f6",
            "partially_received": "#f59e0b",
            "received": "#10b981",
            "cancelled": "#ef4444",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )


@admin.register(PurchaseItem)
class PurchaseItemAdmin(admin.ModelAdmin):
    list_display = (
        "purchase",
        "ingredient",
        "quantity_ordered",
        "quantity_received",
        "unit_cost",
        "total_cost",
        "lot_number",
        "expiry_date",
    )
    list_filter = ("ingredient", "expiry_date")
    search_fields = ("purchase__purchase_number", "ingredient__sku", "lot_number")
    readonly_fields = ("id", "tenant", "total_cost", "created_at", "updated_at")
    autocomplete_fields = ("purchase", "ingredient")
    ordering = ("-created_at",)
    list_select_related = ("purchase", "ingredient")