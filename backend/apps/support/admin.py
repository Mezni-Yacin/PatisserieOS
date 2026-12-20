"""Admin : tickets de support et messages."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import SupportTicket, TicketMessage


class TicketMessageInline(admin.TabularInline):
    model = TicketMessage
    extra = 0
    fields = (
        "sender",
        "body",
        "attachment",
        "is_internal_note",
        "created_at",
    )
    readonly_fields = ("created_at",)
    autocomplete_fields = ("sender",)
    ordering = ("created_at",)
    show_change_link = True


@admin.register(SupportTicket)
class SupportTicketAdmin(admin.ModelAdmin):
    list_display = (
        "ticket_number",
        "subject",
        "tenant",
        "category",
        "priority_badge",
        "status_badge",
        "assigned_to",
        "last_message_at",
        "created_at",
    )
    list_filter = (
        "status",
        "priority",
        "category",
        "tenant",
        "created_at",
    )
    search_fields = (
        "ticket_number",
        "subject",
        "tenant__name",
        "tenant__slug",
        "created_by__email",
        "assigned_to__email",
    )
    readonly_fields = (
        "id",
        "ticket_number",
        "first_response_at",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = (
        "tenant",
        "branch",
        "created_by",
        "assigned_to",
    )
    ordering = ("-last_message_at", "-created_at")
    date_hierarchy = "created_at"
    inlines = [TicketMessageInline]
    list_select_related = ("tenant", "branch", "created_by", "assigned_to")

    fieldsets = (
        (
            None,
            {
                "fields": (
                    "id",
                    "ticket_number",
                    "tenant",
                    "branch",
                )
            },
        ),
        (
            _("Sujet"),
            {
                "fields": (
                    "subject",
                    "category",
                    "priority",
                    "status",
                )
            },
        ),
        (
            _("Assignation"),
            {
                "fields": (
                    "created_by",
                    "assigned_to",
                )
            },
        ),
        (
            _("Cycle de vie"),
            {
                "fields": (
                    "first_response_at",
                    "last_message_at",
                    "resolved_at",
                    "closed_at",
                )
            },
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
            "medium": "#3b82f6",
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

    @admin.display(description=_("Statut"), ordering="status")
    def status_badge(self, obj):
        colors = {
            "open": "#3b82f6",
            "in_progress": "#f59e0b",
            "waiting_customer": "#8b5cf6",
            "resolved": "#10b981",
            "closed": "#6b7280",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )


@admin.register(TicketMessage)
class TicketMessageAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "ticket",
        "sender",
        "is_internal_note",
        "has_attachment",
        "created_at",
    )
    list_filter = ("is_internal_note", "created_at")
    search_fields = (
        "ticket__ticket_number",
        "sender__email",
        "body",
    )
    readonly_fields = ("id", "created_at", "updated_at")
    autocomplete_fields = ("ticket", "sender")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("ticket", "sender")

    @admin.display(description=_("Pièce jointe"), boolean=True)
    def has_attachment(self, obj):
        return bool(obj.attachment)