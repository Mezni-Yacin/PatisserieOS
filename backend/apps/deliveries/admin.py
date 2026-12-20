"""Admin : adresses de livraison et missions de livraison."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Delivery, DeliveryAddress


@admin.register(DeliveryAddress)
class DeliveryAddressAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "recipient_name",
        "recipient_phone",
        "city",
        "governorate",
        "is_default",
        "customer",
        "created_at",
    )
    list_filter = ("is_default", "governorate")
    search_fields = (
        "recipient_name",
        "recipient_phone",
        "city",
        "address_line",
        "customer__phone",
    )
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("customer",)
    ordering = ("-created_at",)
    list_select_related = ("customer",)

    fieldsets = (
        (None, {"fields": ("id", "tenant", "customer")}),
        (
            _("Destinataire"),
            {"fields": ("label", "recipient_name", "recipient_phone")},
        ),
        (
            _("Adresse"),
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
            _("Instructions"),
            {"fields": ("instructions", "is_default")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "order",
        "driver",
        "status_badge",
        "cod_amount_expected",
        "cod_amount_collected",
        "cod_settled",
        "assigned_at",
        "delivered_at",
    )
    list_filter = (
        "status",
        "cod_settled",
        "branch",
        "created_at",
    )
    search_fields = (
        "order__order_number",
        "driver__email",
        "delivery_address__recipient_name",
        "delivery_address__recipient_phone",
    )
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = (
        "order",
        "delivery_zone",
        "delivery_address",
        "driver",
    )
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("order", "driver", "delivery_address")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "order", "branch")}),
        (
            _("Zone & adresse"),
            {
                "fields": (
                    "delivery_zone",
                    "delivery_address",
                    "address_snapshot",
                )
            },
        ),
        (
            _("Livreur & statut"),
            {"fields": ("driver", "status")},
        ),
        (
            _("Paiement à la livraison (COD)"),
            {
                "fields": (
                    "cod_amount_expected",
                    "cod_amount_collected",
                    "cod_settled",
                )
            },
        ),
        (
            _("Suivi"),
            {
                "fields": (
                    "assigned_at",
                    "picked_up_at",
                    "delivered_at",
                    "failure_reason",
                )
            },
        ),
        (
            _("Preuve"),
            {"fields": ("proof_photo",)},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Statut"), ordering="status")
    def status_badge(self, obj):
        colors = {
            "pending": "#6b7280",
            "assigned": "#3b82f6",
            "picked_up": "#f59e0b",
            "in_transit": "#06b6d4",
            "delivered": "#10b981",
            "failed": "#ef4444",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )