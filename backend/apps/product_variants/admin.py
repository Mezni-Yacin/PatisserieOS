"""Admin : variantes de produits."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import ProductVariant


@admin.register(ProductVariant)
class ProductVariantAdmin(admin.ModelAdmin):
    list_display = (
        "sku",
        "name_display",
        "product",
        "price",
        "cost_price",
        "weight_grams",
        "servings",
        "is_default",
        "is_active",
    )
    list_filter = ("is_default", "is_active")
    search_fields = ("sku", "barcode", "name", "product__slug")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("product",)
    ordering = ("product", "sort_order" if False else "created_at")
    list_select_related = ("product",)

    fieldsets = (
        (None, {"fields": ("id", "tenant", "product", "name")}),
        (_("Identification"), {"fields": ("sku", "barcode")}),
        (
            _("Tarification"),
            {"fields": ("price", "cost_price")},
        ),
        (
            _("Caractéristiques"),
            {"fields": ("weight_grams", "servings")},
        ),
        (
            _("Statut"),
            {"fields": ("is_default", "is_active")},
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