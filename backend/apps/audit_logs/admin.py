"""Admin : journal d'audit (100 % lecture seule)."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "severity_badge",
        "action",
        "entity_type",
        "entity_id",
        "actor",
        "tenant",
        "ip_address",
    )
    list_filter = (
        "severity",
        "action",
        "entity_type",
        "tenant",
        "created_at",
    )
    search_fields = (
        "action",
        "entity_type",
        "entity_id",
        "actor__email",
        "actor_label",
        "request_id",
        "ip_address",
    )
    readonly_fields = (
        "id",
        "tenant",
        "branch",
        "actor",
        "actor_label",
        "action",
        "entity_type",
        "entity_id",
        "changes",
        "severity",
        "ip_address",
        "user_agent",
        "request_id",
        "created_at",
        "updated_at",
    )
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("tenant", "branch", "actor")

    fieldsets = (
        (
            _("Contexte"),
            {
                "fields": (
                    "id",
                    "tenant",
                    "branch",
                    "actor",
                    "actor_label",
                )
            },
        ),
        (
            _("Action"),
            {
                "fields": (
                    "action",
                    "entity_type",
                    "entity_id",
                    "severity",
                )
            },
        ),
        (
            _("Changements"),
            {"fields": ("changes",)},
        ),
        (
            _("Requête"),
            {
                "fields": (
                    "ip_address",
                    "user_agent",
                    "request_id",
                )
            },
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    # --- Immuabilité : aucun ajout/modif/suppression depuis l'admin ---
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description=_("Sévérité"), ordering="severity")
    def severity_badge(self, obj):
        colors = {
            "info": "#3b82f6",
            "warning": "#f59e0b",
            "critical": "#ef4444",
        }
        color = colors.get(obj.severity, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_severity_display(),
        )