"""Admin : coupons et historique d'utilisation."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Coupon, CouponRedemption


class CouponRedemptionInline(admin.TabularInline):
    model = CouponRedemption
    extra = 0
    fields = ("customer", "order", "discount_applied", "created_at")
    readonly_fields = ("created_at",)
    autocomplete_fields = ("customer", "order")
    can_delete = False
    ordering = ("-created_at",)
    max_num = 0


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "promotion",
        "discount_type",
        "discount_value",
        "min_order_amount",
        "max_uses",
        "used_count",
        "starts_at",
        "ends_at",
        "is_active",
    )
    list_filter = ("is_active", "discount_type", "starts_at", "ends_at")
    search_fields = ("code",)
    readonly_fields = ("id", "tenant", "used_count", "created_at", "updated_at")
    autocomplete_fields = ("promotion",)
    ordering = ("-created_at",)
    date_hierarchy = "starts_at"
    inlines = [CouponRedemptionInline]

    fieldsets = (
        (None, {"fields": ("id", "tenant", "code", "promotion")}),
        (
            _("Remise"),
            {
                "fields": (
                    "discount_type",
                    "discount_value",
                    "min_order_amount",
                    "max_discount_amount",
                )
            },
        ),
        (
            _("Limites d'utilisation"),
            {
                "fields": (
                    "max_uses",
                    "max_uses_per_customer",
                    "used_count",
                )
            },
        ),
        (
            _("Période"),
            {"fields": ("starts_at", "ends_at")},
        ),
        (_("Statut"), {"fields": ("is_active",)}),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )


@admin.register(CouponRedemption)
class CouponRedemptionAdmin(admin.ModelAdmin):
    list_display = (
        "coupon",
        "customer",
        "order",
        "discount_applied",
        "created_at",
    )
    list_filter = ("coupon", "created_at")
    search_fields = (
        "coupon__code",
        "customer__phone",
        "customer__email",
        "order__order_number",
    )
    readonly_fields = ("id", "tenant", "created_at", "updated_at")
    autocomplete_fields = ("coupon", "customer", "order")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"