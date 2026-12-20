"""Admin : production (statuts, tâches KDS)."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import ProductionStatus, ProductionTask


@admin.register(ProductionStatus)
class ProductionStatusAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name_display",
        "color_badge",
        "sort_order",
        "is_initial",
        "is_final",
    )
    list_filter = ("is_initial", "is_final")
    search_fields = ("code", "name")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    ordering = ("sort_order", "created_at")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "code", "name")}),
        (
            _("Affichage"),
            {"fields": ("color", "sort_order")},
        ),
        (
            _("Workflow"),
            {"fields": ("is_initial", "is_final")},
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

    @admin.display(description=_("Couleur"))
    def color_badge(self, obj):
        return format_html(
            '<span style="display:inline-block;width:20px;height:20px;'
            'background:{};border-radius:4px;vertical-align:middle;"></span>'
            ' <code>{}</code>',
            obj.color,
            obj.color,
        )


@admin.register(ProductionTask)
class ProductionTaskAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "order",
        "product",
        "variant",
        "quantity",
        "status",
        "priority_badge",
        "assigned_chef",
        "due_at",
        "is_overdue_badge",
    )
    list_filter = (
        "status",
        "priority",
        "branch",
        "assigned_chef",
        "due_at",
    )
    search_fields = (
        "order__order_number",
        "product__slug",
        "variant__sku",
        "assigned_chef__email",
        "notes",
    )
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = (
        "order",
        "order_item",
        "product",
        "variant",
        "status",
        "assigned_chef",
    )
    ordering = ("-created_at",)
    date_hierarchy = "due_at"
    list_select_related = ("order", "product", "variant", "status", "assigned_chef")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "branch")}),
        (
            _("Origine"),
            {"fields": ("order", "order_item")},
        ),
        (
            _("Produit"),
            {"fields": ("product", "variant", "quantity")},
        ),
        (
            _("Workflow"),
            {"fields": ("status", "priority", "assigned_chef")},
        ),
        (
            _("Planning"),
            {
                "fields": (
                    "scheduled_start",
                    "due_at",
                    "started_at",
                    "completed_at",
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

    @admin.display(description=_("Priorité"), ordering="priority")
    def priority_badge(self, obj):
        colors = {
            "low": "#6b7280",
            "normal": "#3b82f6",
            "high": "#f59e0b",
            "urgent": "#ef4444",
        }
        color = colors.get(obj.priority, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_priority_display(),
        )

    @admin.display(description=_("En retard"), boolean=True)
    def is_overdue_badge(self, obj):
        return getattr(obj, "is_overdue", False)