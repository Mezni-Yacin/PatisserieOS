"""Admin : paiements multi-sources."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "source_display",
        "payment_method",
        "provider",
        "amount",
        "currency",
        "status_badge",
        "paid_at",
        "created_at",
    )
    list_filter = (
        "status",
        "payment_method",
        "provider",
        "currency",
        "created_at",
    )
    search_fields = (
        "provider_reference",
        "idempotency_key",
        "order__order_number",
        "pos_sale__sale_number",
    )
    readonly_fields = (
        "id",
        "tenant",
        "idempotency_key",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("order", "pos_sale", "subscription")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("order", "pos_sale", "subscription")

    fieldsets = (
        (None, {"fields": ("id", "tenant")}),
        (
            _("Source"),
            {"fields": ("order", "pos_sale", "subscription")},
        ),
        (
            _("Paiement"),
            {
                "fields": (
                    "payment_method",
                    "provider",
                    "provider_reference",
                    "amount",
                    "currency",
                )
            },
        ),
        (
            _("Statut"),
            {"fields": ("status", "paid_at")},
        ),
        (
            _("Métadonnées provider"),
            {"classes": ("collapse",), "fields": ("raw_metadata",)},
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

    @admin.display(description=_("Source"))
    def source_display(self, obj):
        if obj.order_id:
            return f"Order #{obj.order.order_number}"
        if obj.pos_sale_id:
            return f"POS #{obj.pos_sale.sale_number}"
        if obj.subscription_id:
            return f"Sub #{obj.subscription_id}"
        return "—"

    @admin.display(description=_("Statut"), ordering="status")
    def status_badge(self, obj):
        colors = {
            "pending": "#f59e0b",
            "authorized": "#3b82f6",
            "paid": "#10b981",
            "failed": "#ef4444",
            "refunded": "#6b7280",
            "cancelled": "#6b7280",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )