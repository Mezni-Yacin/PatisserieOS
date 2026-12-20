"""Admin : tenants (pâtisseries clientes)."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Tenant


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "slug",
        "status_badge",
        "email",
        "phone",
        "is_active",
        "created_at",
    )
    list_filter = ("status", "is_active", "default_language", "default_currency", "created_at")
    search_fields = ("name", "slug", "legal_name", "email", "phone", "tax_id")
    readonly_fields = ("id", "created_at", "updated_at")
    prepopulated_fields = {"slug": ("name",)}
    date_hierarchy = "created_at"
    ordering = ("-created_at",)

    fieldsets = (
        (None, {"fields": ("id", "name", "slug", "custom_domain")}),
        (
            _("Informations légales"),
            {
                "fields": (
                    "legal_name",
                    "tax_id",
                    "commercial_register",
                )
            },
        ),
        (
            _("Contact"),
            {"fields": ("email", "phone")},
        ),
        (
            _("État SaaS"),
            {
                "fields": (
                    "status",
                    "trial_ends_at",
                    "is_active",
                )
            },
        ),
        (
            _("Paramètres régionaux"),
            {
                "fields": (
                    "default_currency",
                    "default_language",
                    "supported_languages",
                    "default_vat_rate",
                    "fiscal_stamp_amount",
                )
            },
        ),
        (
            _("Paramètres avancés"),
            {"classes": ("collapse",), "fields": ("settings",)},
        ),
        (
            _("Audit"),
            {
                "classes": ("collapse",),
                "fields": ("created_at", "updated_at"),
            },
        ),
    )

    @admin.display(description=_("Statut"), ordering="status")
    def status_badge(self, obj):
        colors = {
            "trial": "#f59e0b",
            "active": "#10b981",
            "suspended": "#ef4444",
            "cancelled": "#6b7280",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;border-radius:4px;">{}</span>',
            color,
            obj.get_status_display(),
        )