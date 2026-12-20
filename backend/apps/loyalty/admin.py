"""Admin : fidélité (programme, comptes, transactions)."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import LoyaltyAccount, LoyaltyProgram, LoyaltyTransaction


@admin.register(LoyaltyProgram)
class LoyaltyProgramAdmin(admin.ModelAdmin):
    list_display = (
        "name_display",
        "tenant",
        "points_per_tnd",
        "tnd_per_point",
        "min_redeem_points",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active",)
    search_fields = ("name",)
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    ordering = ("-created_at",)

    fieldsets = (
        (None, {"fields": ("id", "tenant", "name")}),
        (
            _("Taux de conversion"),
            {
                "fields": (
                    "points_per_tnd",
                    "tnd_per_point",
                    "min_redeem_points",
                )
            },
        ),
        (_("Statut"), {"fields": ("is_active",)}),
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


class LoyaltyTransactionInline(admin.TabularInline):
    model = LoyaltyTransaction
    extra = 0
    fields = (
        "transaction_type",
        "points_delta",
        "balance_after",
        "description",
        "created_at",
    )
    readonly_fields = ("balance_after", "created_at")
    can_delete = False
    ordering = ("-created_at",)
    max_num = 0


@admin.register(LoyaltyAccount)
class LoyaltyAccountAdmin(admin.ModelAdmin):
    list_display = (
        "customer",
        "points_balance",
        "lifetime_points",
        "tier_badge",
        "created_at",
    )
    list_filter = ("tier",)
    search_fields = (
        "customer__phone",
        "customer__email",
        "customer__first_name",
        "customer__last_name",
    )
    readonly_fields = (
        "id",
        "tenant",
        "lifetime_points",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("customer",)
    ordering = ("-created_at",)
    inlines = [LoyaltyTransactionInline]
    list_select_related = ("customer",)

    fieldsets = (
        (None, {"fields": ("id", "tenant", "customer")}),
        (
            _("Points"),
            {"fields": ("points_balance", "lifetime_points")},
        ),
        (
            _("Palier"),
            {"fields": ("tier",)},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Palier"), ordering="tier")
    def tier_badge(self, obj):
        colors = {
            "bronze": "#b45309",
            "silver": "#6b7280",
            "gold": "#d97706",
            "vip": "#7c3aed",
        }
        color = colors.get(obj.tier, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_tier_display(),
        )


@admin.register(LoyaltyTransaction)
class LoyaltyTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "account",
        "transaction_type",
        "points_delta_badge",
        "balance_after",
        "order",
        "pos_sale",
        "created_at",
    )
    list_filter = ("transaction_type", "created_at")
    search_fields = (
        "account__customer__phone",
        "account__customer__email",
        "order__order_number",
        "description",
    )
    readonly_fields = (
        "id",
        "tenant",
        "balance_after",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("account", "order", "pos_sale")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("account", "order", "pos_sale")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "account")}),
        (
            _("Mouvement"),
            {
                "fields": (
                    "transaction_type",
                    "points_delta",
                    "balance_after",
                    "description",
                )
            },
        ),
        (
            _("Source"),
            {"fields": ("order", "pos_sale")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Delta"), ordering="points_delta")
    def points_delta_badge(self, obj):
        if obj.points_delta is None:
            return "—"
        color = "#10b981" if obj.points_delta > 0 else "#ef4444"
        sign = "+" if obj.points_delta > 0 else ""
        return format_html(
            '<span style="color:{};font-weight:bold;">{}{} pts</span>',
            color,
            sign,
            obj.points_delta,
        )