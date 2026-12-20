"""Admin : fournisseurs."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Supplier


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "contact_name",
        "phone",
        "email",
        "governorate",
        "payment_terms_days",
        "is_active",
        "created_at",
    )
    list_filter = ("is_active", "governorate", "payment_terms_days")
    search_fields = ("name", "contact_name", "phone", "email", "tax_id")
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    ordering = ("name",)

    fieldsets = (
        (None, {"fields": ("id", "tenant", "name", "contact_name")}),
        (
            _("Contact"),
            {"fields": ("phone", "email")},
        ),
        (
            _("Informations légales & adresse"),
            {
                "fields": (
                    "tax_id",
                    "governorate",
                    "address",
                )
            },
        ),
        (
            _("Conditions commerciales"),
            {"fields": ("payment_terms_days",)},
        ),
        (
            _("Statut & notes"),
            {"fields": ("is_active", "notes")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )