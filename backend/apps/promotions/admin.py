"""Admin : promotions automatiques."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Promotion


@admin.register(Promotion)
class PromotionAdmin(admin.ModelAdmin):
    list_display = (
        "name_display",
        "discount_type",
        "discount_value",
        "min_order_amount",
        "starts_at",
        "ends_at",
        "is_active",
    )
    list_filter = ("is_active", "discount_type", "starts_at", "ends_at")
    search_fields = ("name",)
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    filter_horizontal = ("applicable_categories", "applicable_products")
    ordering = ("-created_at",)
    date_hierarchy = "starts_at"

    fieldsets = (
        (None, {"fields": ("id", "tenant", "name", "description")}),
        (
            _("Remise"),
            {"fields": ("discount_type", "discount_value", "min_order_amount")},
        ),
        (
            _("Période"),
            {"fields": ("starts_at", "ends_at")},
        ),
        (
            _("Ciblage"),
            {"fields": ("applicable_categories", "applicable_products")},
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