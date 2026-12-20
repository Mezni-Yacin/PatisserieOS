"""Admin : stock, mouvements, recettes."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import InventoryItem, Recipe, RecipeItem, StockMovement


class RecipeItemInline(admin.TabularInline):
    model = RecipeItem
    extra = 0
    fields = ("ingredient", "quantity")
    autocomplete_fields = ("ingredient",)


@admin.register(InventoryItem)
class InventoryItemAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "ingredient",
        "branch",
        "quantity_on_hand",
        "reserved_quantity",
        "reorder_level",
        "unit_cost",
        "lot_number",
        "expiry_date",
    )
    list_filter = ("branch", "expiry_date")
    search_fields = ("ingredient__sku", "ingredient__name", "lot_number")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("ingredient", "branch")
    ordering = ("expiry_date", "-created_at")
    list_select_related = ("ingredient", "branch")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "ingredient", "branch")}),
        (
            _("Stock"),
            {
                "fields": (
                    "quantity_on_hand",
                    "reserved_quantity",
                    "reorder_level",
                )
            },
        ),
        (
            _("Coût & lot"),
            {"fields": ("unit_cost", "lot_number", "expiry_date")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "inventory_item",
        "movement_type",
        "quantity_delta_badge",
        "balance_after",
        "reference_type",
        "performed_by",
        "created_at",
    )
    list_filter = ("movement_type", "reference_type", "created_at")
    search_fields = (
        "inventory_item__ingredient__sku",
        "inventory_item__lot_number",
        "reference_id",
        "reason",
    )
    readonly_fields = (
        "id",
        "tenant",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("inventory_item", "performed_by")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("inventory_item", "performed_by")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "inventory_item")}),
        (
            _("Mouvement"),
            {
                "fields": (
                    "movement_type",
                    "quantity_delta",
                    "balance_after",
                    "unit_cost",
                )
            },
        ),
        (
            _("Référence"),
            {"fields": ("reference_type", "reference_id", "reason")},
        ),
        (
            _("Traçabilité"),
            {"fields": ("performed_by",)},
        ),
        (
            _("Idempotence"),
            {"classes": ("collapse",), "fields": ("idempotency_key",)},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Delta"), ordering="quantity_delta")
    def quantity_delta_badge(self, obj):
        if obj.quantity_delta is None:
            return "—"
        color = "#10b981" if obj.quantity_delta > 0 else "#ef4444"
        sign = "+" if obj.quantity_delta > 0 else ""
        return format_html(
            '<span style="color:{};font-weight:bold;">{}{}</span>',
            color,
            sign,
            obj.quantity_delta,
        )


@admin.register(Recipe)
class RecipeAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "product",
        "variant",
        "yield_quantity",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active",)
    search_fields = ("name", "product__slug", "variant__sku")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("product", "variant")
    ordering = ("-created_at",)
    inlines = [RecipeItemInline]
    list_select_related = ("product", "variant")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "product", "variant", "name")}),
        (
            _("Rendement"),
            {"fields": ("yield_quantity", "is_active")},
        ),
        (
            _("Instructions"),
            {"classes": ("collapse",), "fields": ("instructions",)},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )


@admin.register(RecipeItem)
class RecipeItemAdmin(admin.ModelAdmin):
    list_display = ("id", "recipe", "ingredient", "quantity")
    list_filter = ("recipe",)
    search_fields = ("recipe__name", "ingredient__sku", "ingredient__name")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("recipe", "ingredient")
    ordering = ("-created_at",)