"""Admin : remboursements."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Refund


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "payment",
        "order",
        "amount",
        "status_badge",
        "processed_by",
        "processed_at",
        "created_at",
    )
    list_filter = ("status", "created_at", "processed_at")
    search_fields = (
        "payment__provider_reference",
        "payment__order__order_number",
        "order__order_number",
        "reference",
        "reason",
    )
    readonly_fields = (
        "id",
        "tenant",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("payment", "order", "processed_by")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("payment", "order", "processed_by")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "payment", "order")}),
        (
            _("Remboursement"),
            {"fields": ("amount", "reason", "reference")},
        ),
        (
            _("Traitement"),
            {"fields": ("status", "processed_by", "processed_at")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Statut"), ordering="status")
    def status_badge(self, obj):
        colors = {
            "pending": "#f59e0b",
            "approved": "#3b82f6",
            "completed": "#10b981",
            "rejected": "#ef4444",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )