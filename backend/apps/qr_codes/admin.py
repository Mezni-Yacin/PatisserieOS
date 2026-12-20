"""Admin : QR codes (menu, table, produit)."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import QRCode


@admin.register(QRCode)
class QRCodeAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "label",
        "qr_type_badge",
        "table_number",
        "product",
        "branch",
        "scan_count",
        "is_active",
        "created_at",
    )
    list_filter = ("qr_type", "is_active", "branch")
    search_fields = ("code", "label", "table_number", "product__slug")
    readonly_fields = (
        "id",
        "tenant",
        "scan_count",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("product", "branch")
    ordering = ("-created_at",)
    list_select_related = ("product", "branch")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "code", "label")}),
        (
            _("Type & cible"),
            {"fields": ("qr_type", "table_number", "product", "branch")},
        ),
        (
            _("Cible"),
            {"fields": ("target_url", "image")},
        ),
        (
            _("Statistiques"),
            {"fields": ("scan_count", "is_active")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Type"), ordering="qr_type")
    def qr_type_badge(self, obj):
        colors = {
            "menu": "#3b82f6",
            "table": "#10b981",
            "product": "#f59e0b",
        }
        color = colors.get(obj.qr_type, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_qr_type_display(),
        )