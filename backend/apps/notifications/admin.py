"""Admin : notifications et jetons d'appareil."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import DeviceToken, Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "recipient",
        "tenant",
        "channel_badge",
        "event_type",
        "title_display",
        "is_read",
        "sent_at",
        "created_at",
    )
    list_filter = (
        "channel",
        "is_read",
        "event_type",
        "created_at",
    )
    search_fields = (
        "recipient__email",
        "recipient__first_name",
        "recipient__last_name",
        "event_type",
    )
    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("tenant", "recipient")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("tenant", "recipient")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "recipient", "channel", "event_type")}),
        (
            _("Contenu"),
            {"fields": ("title", "body", "data")},
        ),
        (
            _("Statut"),
            {"fields": ("is_read", "read_at", "sent_at")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Canal"), ordering="channel")
    def channel_badge(self, obj):
        colors = {
            "in_app": "#3b82f6",
            "push": "#8b5cf6",
            "email": "#f59e0b",
            "sms": "#10b981",
            "whatsapp": "#22c55e",
        }
        color = colors.get(obj.channel, "#6b7280")
        return format_html(
            '<span style="background:{};color:#fff;padding:2px 8px;'
            'border-radius:4px;font-size:11px;">{}</span>',
            color,
            obj.get_channel_display(),
        )

    @admin.display(description=_("Titre"))
    def title_display(self, obj):
        if isinstance(obj.title, dict):
            return obj.title.get("fr") or obj.title.get("ar") or obj.title.get("en") or "—"
        return str(obj.title)


@admin.register(DeviceToken)
class DeviceTokenAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "platform",
        "token_short",
        "is_active",
        "created_at",
    )
    list_filter = ("platform", "is_active")
    search_fields = ("user__email", "token")
    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("user",)
    ordering = ("-created_at",)
    list_select_related = ("user",)

    fieldsets = (
        (None, {"fields": ("id", "user", "platform", "token", "is_active")}),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Token"))
    def token_short(self, obj):
        if not obj.token:
            return "—"
        return f"{obj.token[:24]}…"