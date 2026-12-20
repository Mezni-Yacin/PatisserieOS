"""Admin : commandes et historique de statut."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Order, OrderStatusHistory


class OrderStatusHistoryInline(admin.TabularInline):
    model = OrderStatusHistory
    extra = 0
    fields = ("from_status", "to_status", "changed_by", "comment", "created_at")
    readonly_fields = ("from_status", "to_status", "changed_by", "comment", "created_at")
    can_delete = False
    ordering = ("-created_at",)
    max_num = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "customer",
        "branch",
        "order_type",
        "source",
        "status_badge",
        "payment_badge",
        "grand_total",
        "scheduled_for",
        "created_at",
    )
    list_filter = (
        "status",
        "payment_status",
        "order_type",
        "source",
        "branch",
        "created_at",
    )
    search_fields = (
        "order_number",
        "customer__phone",
        "customer__email",
        "customer__first_name",
        "customer__last_name",
    )
    readonly_fields = (
        "id",
        "tenant",
        "idempotency_key",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("customer", "branch", "coupon")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    inlines = [OrderStatusHistoryInline]
    list_select_related = ("customer", "branch", "coupon")

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "id",
                    "tenant",
                    "order_number",
                    "customer",
                    "branch",
                    "coupon",
                )
            },
        ),
        (
            _("Type & source"),
            {"fields": ("order_type", "source", "scheduled_for")},
        ),
        (
            _("Montants (calculés backend)"),
            {
                "fields": (
                    "subtotal",
                    "discount_total",
                    "delivery_fee",
                    "tax_total",
                    "fiscal_stamp_amount",
                    "grand_total",
                )
            },
        ),
        (
            _("Acomptes"),
            {
                "fields": (
                    "deposit_required",
                    "deposit_paid",
                )
            },
        ),
        (
            _("Statut"),
            {"fields": ("status", "payment_status")},
        ),
        (
            _("Notes"),
            {"fields": ("customer_notes", "internal_notes")},
        ),
        (
            _("Idempotence"),
            {
                "classes": ("collapse",),
                "fields": ("idempotency_key",),
            },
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
            "confirmed": "#3b82f6",
            "in_production": "#f59e0b",
            "ready": "#8b5cf6",
            "out_for_delivery": "#06b6d4",
            "delivered": "#10b981",
            "cancelled": "#ef4444",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )

    @admin.display(description=_("Paiement"), ordering="payment_status")
    def payment_badge(self, obj):
        colors = {
            "unpaid": "#ef4444",
            "partially_paid": "#f59e0b",
            "paid": "#10b981",
            "refunded": "#6b7280",
        }
        color = colors.get(obj.payment_status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_payment_status_display(),
        )


@admin.register(OrderStatusHistory)
class OrderStatusHistoryAdmin(admin.ModelAdmin):
    list_display = (
        "order",
        "from_status",
        "to_status",
        "changed_by",
        "created_at",
    )
    list_filter = ("to_status", "from_status")
    search_fields = ("order__order_number", "changed_by__email")
    readonly_fields = (
        "id",
        "tenant",
        "order",
        "from_status",
        "to_status",
        "changed_by",
        "comment",
        "created_at",
    )
    ordering = ("-created_at",)

    def has_add_permission(self, request):
        # Les entrées d'historique sont créées par Order.transition_to().
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False