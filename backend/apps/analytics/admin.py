"""Admin : métriques journalières (lecture seule)."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import DailyBranchMetric


@admin.register(DailyBranchMetric)
class DailyBranchMetricAdmin(admin.ModelAdmin):
    list_display = (
        "date",
        "branch",
        "orders_count",
        "pos_sales_count",
        "gross_revenue",
        "net_revenue",
        "discounts_total",
        "refunds_total",
        "average_basket",
        "new_customers_count",
        "computed_at",
    )
    list_filter = ("branch", "date")
    search_fields = ("branch__code",)
    readonly_fields = (
        "id",
        "tenant",
        "date",
        "orders_count",
        "pos_sales_count",
        "gross_revenue",
        "net_revenue",
        "discounts_total",
        "refunds_total",
        "average_basket",
        "new_customers_count",
        "computed_at",
        "created_at",
        "updated_at",
    )
    ordering = ("-date",)
    date_hierarchy = "date"
    list_select_related = ("branch",)

    fieldsets = (
        (
            None,
            {"fields": ("id", "tenant", "branch", "date")},
        ),
        (
            _("Transactions"),
            {"fields": ("orders_count", "pos_sales_count", "new_customers_count")},
        ),
        (
            _("Montants"),
            {
                "fields": (
                    "gross_revenue",
                    "net_revenue",
                    "discounts_total",
                    "refunds_total",
                    "average_basket",
                )
            },
        ),
        (
            _("Fraîcheur"),
            {"fields": ("computed_at",)},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    # Lecture seule — les métriques sont calculées par le job Celery.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False