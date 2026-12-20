"""Admin : caisses et sessions de caisse."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import CashRegister, CashSession


@admin.register(CashRegister)
class CashRegisterAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "branch",
        "hardware_id",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "branch")
    search_fields = ("code", "name", "hardware_id", "branch__code")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("branch",)
    ordering = ("branch", "code")
    list_select_related = ("branch",)


@admin.register(CashSession)
class CashSessionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "cash_register",
        "opened_by",
        "status_badge",
        "opening_balance",
        "expected_closing_balance",
        "actual_closing_balance",
        "difference_badge",
        "opened_at",
        "closed_at",
    )
    list_filter = (
        "status",
        "cash_register__branch",
        "opened_at",
    )
    search_fields = (
        "cash_register__code",
        "opened_by__email",
        "closed_by__email",
    )
    readonly_fields = (
        "id",
        "tenant",
        "difference_amount",
        "opened_at",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = (
        "cash_register",
        "opened_by",
        "closed_by",
    )
    ordering = ("-opened_at",)
    date_hierarchy = "opened_at"
    list_select_related = ("cash_register", "opened_by", "closed_by")

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "id",
                    "tenant",
                    "cash_register",
                )
            },
        ),
        (
            _("Ouverture"),
            {
                "fields": (
                    "opened_by",
                    "opened_at",
                    "opening_balance",
                )
            },
        ),
        (
            _("Clôture"),
            {
                "fields": (
                    "status",
                    "closed_by",
                    "closed_at",
                    "expected_closing_balance",
                    "actual_closing_balance",
                    "difference_amount",
                )
            },
        ),
        (
            _("Notes"),
            {"fields": ("notes",)},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Statut"), ordering="status")
    def status_badge(self, obj):
        color = "#10b981" if obj.status == "open" else "#6b7280"
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )

    @admin.display(description=_("Écart"), ordering="difference_amount")
    def difference_badge(self, obj):
        if obj.difference_amount is None:
            return "—"
        if obj.difference_amount == 0:
            color = "#10b981"
        elif obj.difference_amount > 0:
            color = "#3b82f6"
        else:
            color = "#ef4444"
        return format_html(
            '<span style="color:{};font-weight:bold;">{} TND</span>',
            color,
            obj.difference_amount,
        )