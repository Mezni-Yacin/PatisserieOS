"""Admin : ingrédients."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Ingredient


@admin.register(Ingredient)
class IngredientAdmin(admin.ModelAdmin):
    list_display = (
        "sku",
        "name_display",
        "unit",
        "average_unit_cost",
        "shelf_life_days",
        "is_active",
    )
    list_filter = ("unit", "is_active")
    search_fields = ("sku", "name")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    ordering = ("sku",)

    fieldsets = (
        (None, {"fields": ("id", "tenant", "name", "sku")}),
        (
            _("Unité & coût"),
            {"fields": ("unit", "average_unit_cost")},
        ),
        (
            _("Allergènes & conservation"),
            {"fields": ("allergen_info", "shelf_life_days")},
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