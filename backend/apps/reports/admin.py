"""Admin : exports de rapports (générés par Celery)."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import ReportExport


@admin.register(ReportExport)
class ReportExportAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "report_type",
        "export_format",
        "status_badge",
        "branch",
        "period_start",
        "period_end",
        "requested_by",
        "created_at",
        "has_file",
    )
    list_filter = (
        "status",
        "report_type",
        "export_format",
        "created_at",
    )
    search_fields = (
        "requested_by__email",
        "branch__code",
        "error_message",
    )
    readonly_fields = (
        "id",
        "tenant",
        "status",
        "file",
        "error_message",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("branch", "requested_by")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("branch", "requested_by")

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "id",
                    "tenant",
                    "report_type",
                    "export_format",
                )
            },
        ),
        (
            _("Périmètre"),
            {
                "fields": (
                    "branch",
                    "period_start",
                    "period_end",
                )
            },
        ),
        (
            _("Demande"),
            {"fields": ("requested_by",)},
        ),
        (
            _("Traitement (géré par Celery)"),
            {
                "fields": (
                    "status",
                    "file",
                    "error_message",
                )
            },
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
            "processing": "#3b82f6",
            "ready": "#10b981",
            "failed": "#ef4444",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )

    @admin.display(description=_("Fichier prêt"), boolean=True)
    def has_file(self, obj):
        return bool(obj.file)