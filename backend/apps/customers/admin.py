"""Admin : fiches clients."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Customer


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = (
        "phone",
        "first_name",
        "last_name",
        "email",
        "orders_count",
        "total_spent",
        "accepts_marketing",
        "is_active",
        "created_at",
    )
    list_filter = (
        "is_active",
        "accepts_marketing",
        "created_at",
    )
    search_fields = ("phone", "email", "first_name", "last_name", "tax_id")
    readonly_fields = ("id", "tenant", "orders_count", "total_spent", "created_at", "updated_at")
    autocomplete_fields = ("user",)
    date_hierarchy = "created_at"
    ordering = ("-created_at",)

    fieldsets = (
        (None, {"fields": ("id", "tenant", "user")}),
        (
            _("Identité"),
            {"fields": ("first_name", "last_name", "birth_date")},
        ),
        (
            _("Contact"),
            {"fields": ("email", "phone")},
        ),
        (
            _("B2B"),
            {"fields": ("tax_id",)},
        ),
        (
            _("Statistiques (calculées)"),
            {
                "classes": ("collapse",),
                "fields": ("orders_count", "total_spent"),
            },
        ),
        (
            _("Préférences"),
            {"fields": ("accepts_marketing", "is_active", "notes")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        # orders_count et total_spent sont calculés par un service.
        base = super().get_readonly_fields(request, obj)
        return base