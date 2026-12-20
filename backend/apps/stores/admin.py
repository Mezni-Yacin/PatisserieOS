"""Admin : boutique (1 par tenant)."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Store


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = (
        "name_display",
        "tenant",
        "is_published",
        "accepts_online_orders",
        "accepts_custom_cakes",
        "contact_phone",
        "created_at",
    )
    list_filter = (
        "is_published",
        "accepts_online_orders",
        "accepts_custom_cakes",
    )
    search_fields = ("name", "contact_email", "contact_phone")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    list_select_related = ("tenant",)

    fieldsets = (
        (None, {"fields": ("id", "tenant", "name", "tagline", "description")}),
        (
            _("Identité visuelle"),
            {
                "fields": (
                    "logo",
                    "cover_image",
                    "primary_color",
                    "secondary_color",
                )
            },
        ),
        (
            _("Contact"),
            {
                "fields": (
                    "contact_email",
                    "contact_phone",
                    "whatsapp_number",
                    "facebook_url",
                    "instagram_url",
                )
            },
        ),
        (
            _("Paramètres commerciaux"),
            {
                "fields": (
                    "accepts_online_orders",
                    "accepts_custom_cakes",
                    "min_custom_cake_lead_hours",
                    "is_published",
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