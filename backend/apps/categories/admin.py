"""Admin : catégories hiérarchiques."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Category


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = (
        "name_display",
        "slug",
        "parent",
        "sort_order",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "parent")
    search_fields = ("slug", "name")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    prepopulated_fields = {"slug": ("name",)}
    autocomplete_fields = ("parent",)
    ordering = ("sort_order", "slug")
    list_select_related = ("parent",)

    fieldsets = (
        (None, {"fields": ("id", "tenant", "parent", "name", "slug")}),
        (_("Description"), {"fields": ("description", "image")}),
        (_("Affichage"), {"fields": ("sort_order", "is_active")}),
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

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("parent")