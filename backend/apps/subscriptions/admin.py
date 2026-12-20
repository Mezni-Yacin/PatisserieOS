"""Admin : plans tarifaires et abonnements SaaS."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Plan, Subscription


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name_display",
        "monthly_price",
        "yearly_price",
        "trial_days",
        "max_branches",
        "max_users",
        "max_products",
        "is_active",
        "sort_order",
    )
    list_filter = ("is_active",)
    search_fields = ("code", "name")
    readonly_fields = ("id", "created_at", "updated_at")
    ordering = ("sort_order", "monthly_price")

    fieldsets = (
        (None, {"fields": ("id", "code", "name", "description")}),
        (
            _("Tarification"),
            {
                "fields": (
                    "monthly_price",
                    "yearly_price",
                    "trial_days",
                )
            },
        ),
        (
            _("Quotas"),
            {
                "fields": (
                    "max_branches",
                    "max_users",
                    "max_products",
                )
            },
        ),
        (
            _("Fonctionnalités"),
            {"fields": ("features",)},
        ),
        (
            _("Statut"),
            {"fields": ("is_active", "sort_order")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Nom"))
    def name_display(self, obj):
        if isinstance(obj.name, dict):
            return obj.name.get("fr") or obj.name.get("ar") or obj.name.get("en") or "—"
        return str(obj.name)


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        "tenant",
        "plan",
        "billing_cycle",
        "status",
        "price_at_subscription",
        "starts_at",
        "ends_at",
        "auto_renew",
    )
    list_filter = (
        "status",
        "billing_cycle",
        "auto_renew",
        "plan",
    )
    search_fields = ("tenant__slug", "tenant__name", "plan__code")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("tenant", "plan")
    ordering = ("-created_at",)
    date_hierarchy = "starts_at"
    list_select_related = ("tenant", "plan")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "plan")}),
        (
            _("Facturation"),
            {
                "fields": (
                    "billing_cycle",
                    "price_at_subscription",
                )
            },
        ),
        (
            _("Période"),
            {
                "fields": (
                    "starts_at",
                    "ends_at",
                    "auto_renew",
                )
            },
        ),
        (
            _("Statut"),
            {"fields": ("status", "cancelled_at")},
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