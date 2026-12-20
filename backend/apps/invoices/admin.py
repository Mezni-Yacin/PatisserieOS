"""Admin : factures (B2C, B2B, avoirs, SaaS)."""

from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Invoice


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "invoice_number",
        "invoice_type",
        "status_badge",
        "customer_name",
        "customer_tax_id",
        "subtotal_ht",
        "vat_amount",
        "fiscal_stamp_amount",
        "total_ttc",
        "issued_at",
    )
    list_filter = (
        "invoice_type",
        "status",
        "issued_at",
        "created_at",
    )
    search_fields = (
        "invoice_number",
        "customer_name",
        "customer_tax_id",
        "order__order_number",
        "pos_sale__sale_number",
    )
    readonly_fields = (
        "id",
        "tenant",
        "created_at",
        "updated_at",
        "expected_total_ttc_display",
    )
    autocomplete_fields = (
        "branch",
        "order",
        "pos_sale",
        "subscription",
        "original_invoice",
    )
    ordering = ("-issued_at", "-created_at")
    date_hierarchy = "issued_at"
    list_select_related = (
        "branch",
        "order",
        "pos_sale",
        "subscription",
        "original_invoice",
    )

    fieldsets = (
        (None, {"fields": ("id", "tenant", "invoice_number", "invoice_type", "status")}),
        (
            _("Origine"),
            {
                "fields": (
                    "branch",
                    "order",
                    "pos_sale",
                    "subscription",
                    "original_invoice",
                )
            },
        ),
        (
            _("Coordonnées fiscales"),
            {
                "fields": (
                    "issuer_tax_id",
                    "customer_name",
                    "customer_tax_id",
                    "customer_address",
                )
            },
        ),
        (
            _("Montants (TND)"),
            {
                "fields": (
                    "subtotal_ht",
                    "vat_amount",
                    "fiscal_stamp_amount",
                    "total_ttc",
                    "expected_total_ttc_display",
                    "vat_breakdown",
                )
            },
        ),
        (
            _("Fichier"),
            {"fields": ("pdf_file",)},
        ),
        (
            _("Cycle de vie"),
            {
                "fields": (
                    "issued_at",
                    "cancelled_at",
                    "cancelled_reason",
                )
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
            "draft": "#6b7280",
            "issued": "#10b981",
            "cancelled": "#ef4444",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )

    @admin.display(description=_("Total TTC attendu"))
    def expected_total_ttc_display(self, obj):
        return obj.expected_total_ttc

    def save_model(self, request, obj, form, change):
        # Si on émet une facture sans date, on la pose automatiquement.
        if obj.status == Invoice.Status.ISSUED and not obj.issued_at:
            obj.issued_at = timezone.now()
        super().save_model(request, obj, form, change)