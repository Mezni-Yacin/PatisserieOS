"""Admin : avis clients."""

from django.contrib import admin
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "customer",
        "product",
        "order",
        "rating_stars",
        "is_verified_purchase",
        "is_approved",
        "has_reply",
        "created_at",
    )
    list_filter = (
        "rating",
        "is_approved",
        "is_verified_purchase",
        "created_at",
    )
    search_fields = (
        "customer__phone",
        "customer__email",
        "customer__first_name",
        "customer__last_name",
        "product__slug",
        "order__order_number",
        "comment",
    )
    readonly_fields = (
        "id",
        "tenant",
        "created_at",
        "updated_at",
    )
    autocomplete_fields = ("customer", "product", "order")
    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    list_select_related = ("customer", "product", "order")

    fieldsets = (
        (None, {"fields": ("id", "tenant", "customer")}),
        (
            _("Cible"),
            {"fields": ("product", "order")},
        ),
        (
            _("Avis"),
            {"fields": ("rating", "comment")},
        ),
        (
            _("Vérification"),
            {"fields": ("is_verified_purchase", "is_approved")},
        ),
        (
            _("Réponse"),
            {"fields": ("reply", "replied_at")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Note"), ordering="rating")
    def rating_stars(self, obj):
        if obj.rating is None:
            return "—"
        full = "★" * obj.rating
        empty = "☆" * (5 - obj.rating)
        color = "#f59e0b" if obj.rating >= 4 else ("#ef4444" if obj.rating <= 2 else "#6b7280")
        return format_html(
            '<span style="color:{};font-size:14px;">{}{}</span>',
            color,
            full,
            empty,
        )

    @admin.display(description=_("Répondu"), boolean=True)
    def has_reply(self, obj):
        return bool(obj.reply)