"""Admin : produits, images, disponibilités par succursale."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import BranchProductAvailability, Product, ProductImage


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 0
    fields = ("image", "alt_text", "is_primary", "sort_order")
    ordering = ("sort_order",)


class BranchProductAvailabilityInline(admin.TabularInline):
    model = BranchProductAvailability
    extra = 0
    fields = (
        "branch",
        "is_available",
        "price_override",
        "daily_stock_limit",
    )
    autocomplete_fields = ("branch",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "slug",
        "name_display",
        "category",
        "product_type",
        "base_price",
        "tax_rate",
        "is_active",
        "is_available_online",
        "is_available_pos",
        "is_featured",
    )
    list_filter = (
        "product_type",
        "is_active",
        "is_available_online",
        "is_available_pos",
        "is_featured",
        "is_customizable",
        "category",
    )
    search_fields = ("slug", "sku", "barcode", "name")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("category",)
    prepopulated_fields = {"slug": ("name",)}
    ordering = ("-created_at",)
    inlines = [ProductImageInline, BranchProductAvailabilityInline]
    list_select_related = ("category",)

    fieldsets = (
        (None, {"fields": ("id", "tenant", "category", "name", "slug")}),
        (_("Identification"), {"fields": ("sku", "barcode")}),
        (
            _("Description"),
            {
                "fields": (
                    "short_description",
                    "description",
                )
            },
        ),
        (
            _("Tarification & production"),
            {
                "fields": (
                    "product_type",
                    "base_price",
                    "tax_rate",
                    "preparation_time_minutes",
                )
            },
        ),
        (
            _("Attributs"),
            {"fields": ("allergens", "is_customizable")},
        ),
        (
            _("Disponibilité"),
            {
                "fields": (
                    "is_available_online",
                    "is_available_pos",
                    "is_featured",
                    "is_active",
                )
            },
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


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
    list_display = ("product", "is_primary", "sort_order", "created_at")
    list_filter = ("is_primary",)
    search_fields = ("product__slug", "alt_text")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("product",)
    ordering = ("-created_at",)


@admin.register(BranchProductAvailability)
class BranchProductAvailabilityAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "branch",
        "is_available",
        "price_override",
        "daily_stock_limit",
    )
    list_filter = ("is_available", "branch")
    search_fields = ("product__slug", "branch__code")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("product", "branch")
    ordering = ("-created_at",)