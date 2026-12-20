"""Admin : personnalisation de produits."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Customization, CustomizationOption, ProductCustomization


class CustomizationOptionInline(admin.TabularInline):
    model = CustomizationOption
    extra = 0
    fields = (
        "name",
        "extra_price",
        "is_default",
        "is_active",
        "sort_order",
    )
    ordering = ("sort_order", "created_at")


class ProductCustomizationInline(admin.TabularInline):
    model = ProductCustomization
    extra = 0
    fields = ("customization", "sort_order")
    autocomplete_fields = ("customization",)
    ordering = ("sort_order", "created_at")


@admin.register(Customization)
class CustomizationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name_display",
        "input_type",
        "is_required",
        "max_selections",
        "options_count",
        "sort_order",
        "is_active",
    )
    list_filter = ("input_type", "is_required", "is_active")
    search_fields = ("name",)
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    ordering = ("sort_order", "created_at")
    inlines = [CustomizationOptionInline]

    fieldsets = (
        (None, {"fields": ("id", "tenant", "name")}),
        (
            _("Type de saisie"),
            {"fields": ("input_type", "is_required", "max_selections")},
        ),
        (
            _("Affichage"),
            {"fields": ("sort_order", "is_active")},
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

    @admin.display(description=_("Options"))
    def options_count(self, obj):
        return obj.options.count()


@admin.register(CustomizationOption)
class CustomizationOptionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name_display",
        "customization",
        "extra_price",
        "is_default",
        "is_active",
        "sort_order",
    )
    list_filter = ("is_default", "is_active", "customization")
    search_fields = ("name", "customization__name")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("customization",)
    ordering = ("customization", "sort_order")
    list_select_related = ("customization",)

    @admin.display(description=_("Nom"))
    def name_display(self, obj):
        if isinstance(obj.name, dict):
            return obj.name.get("fr") or obj.name.get("ar") or obj.name.get("en") or "—"
        return str(obj.name)


@admin.register(ProductCustomization)
class ProductCustomizationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "product",
        "customization",
        "sort_order",
        "created_at",
    )
    list_filter = ("customization",)
    search_fields = ("product__slug", "customization__name")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("product", "customization")
    ordering = ("product", "sort_order")
    list_select_related = ("product", "customization")