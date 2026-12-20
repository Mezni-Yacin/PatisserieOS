"""Admin : utilisateurs."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Admin utilisateur (email comme identifiant, pas username)."""

    ordering = ("-created_at",)
    list_display = (
        "email",
        "full_name",
        "phone",
        "is_active",
        "is_platform_admin",
        "is_staff",
        "is_verified",
        "created_at",
    )
    list_filter = (
        "is_active",
        "is_staff",
        "is_superuser",
        "is_platform_admin",
        "is_verified",
        "preferred_language",
        "created_at",
    )
    search_fields = ("email", "first_name", "last_name", "phone")
    readonly_fields = ("id", "created_at", "updated_at", "last_login", "last_login_ip")
    date_hierarchy = "created_at"

    # `UserAdmin` (Django) définit fieldsets avec `username` — on les redéfinit
    fieldsets = (
        (None, {"fields": ("id", "email", "password")}),
        (
            _("Informations personnelles"),
            {
                "fields": (
                    "first_name",
                    "last_name",
                    "phone",
                    "avatar",
                    "preferred_language",
                )
            },
        ),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "is_platform_admin",
                    "is_verified",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        (
            _("Audit"),
            {
                "classes": ("collapse",),
                "fields": ("last_login", "last_login_ip", "created_at", "updated_at"),
            },
        ),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "first_name",
                    "last_name",
                    "phone",
                    "password1",
                    "password2",
                    "is_active",
                    "is_staff",
                    "is_platform_admin",
                ),
            },
        ),
    )

    def full_name(self, obj):
        return obj.full_name
    full_name.short_description = _("Nom complet")