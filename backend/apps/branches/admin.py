"""Admin : succursales et zones de livraison."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Branch, DeliveryZone


class DeliveryZoneInline(admin.TabularInline):
    model = DeliveryZone
    extra = 0
    fields = (
        "name",
        "governorate",
        "delivery_fee",
        "free_delivery_threshold",
        "min_order_amount",
        "estimated_minutes",
        "is_active",
    )
    show_change_link = True


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name_display",
        "governorate",
        "city",
        "is_main",
        "is_active",
        "supports_delivery",
        "supports_pickup",
    )
    list_filter = (
        "is_main",
        "is_active",
        "governorate",
        "supports_delivery",
        "supports_pickup",
        "supports_pos",
    )
    search_fields = ("code", "name", "city", "address_line", "phone")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    ordering = ("-is_main", "code")
    inlines = [DeliveryZoneInline]

    fieldsets = (
        (None, {"fields": ("id", "tenant", "code", "name")}),
        (_("Contact"), {"fields": ("phone", "whatsapp_number", "email")}),
        (
            _("Localisation"),
            {
                "fields": (
                    "governorate",
                    "city",
                    "address_line",
                    "postal_code",
                    "latitude",
                    "longitude",
                )
            },
        ),
        (
            _("Horaires & services"),
            {
                "fields": (
                    "opening_hours",
                    "supports_pickup",
                    "supports_delivery",
                    "supports_pos",
                )
            },
        ),
        (
            _("Statut"),
            {"fields": ("is_main", "is_active")},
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

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_platform_admin:
            return qs
        # Non-platform-admin : restreindre aux tenants de l'utilisateur
        # (à connecter plus tard avec UserRole)
        return qs


@admin.register(DeliveryZone)
class DeliveryZoneAdmin(admin.ModelAdmin):
    list_display = (
        "name_display",
        "branch",
        "governorate",
        "delivery_fee",
        "free_delivery_threshold",
        "min_order_amount",
        "estimated_minutes",
        "is_active",
    )
    list_filter = ("is_active", "governorate")
    search_fields = ("name", "governorate", "branch__code")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("branch",)
    ordering = ("branch", "governorate")

    @admin.display(description=_("Nom"))
    def name_display(self, obj):
        if isinstance(obj.name, dict):
            return obj.name.get("fr") or obj.name.get("ar") or obj.name.get("en") or "—"
        return str(obj.name)