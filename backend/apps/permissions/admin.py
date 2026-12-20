"""Admin : RBAC (rôles, permissions, attributions)."""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import (
    Permission,
    Role,
    RolePermission,
    UserPermissionOverride,
    UserRole,
)


class RolePermissionInline(admin.TabularInline):
    model = RolePermission
    extra = 0
    autocomplete_fields = ("permission",)
    fields = ("permission",)


class UserRoleInline(admin.TabularInline):
    model = UserRole
    extra = 0
    fields = ("user", "tenant", "branch", "is_active", "assigned_by")
    autocomplete_fields = ("user", "tenant", "branch", "assigned_by")


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ("code", "module", "name")
    list_filter = ("module",)
    search_fields = ("code", "module", "name")
    readonly_fields = ("id", "created_at", "updated_at")
    ordering = ("module", "code")


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name_display",
        "scope",
        "tenant",
        "is_system",
        "permissions_count",
    )
    list_filter = ("scope", "is_system", "tenant")
    search_fields = ("code", "name")
    readonly_fields = ("id", "created_at", "updated_at")
    autocomplete_fields = ("tenant",)
    inlines = [RolePermissionInline]
    ordering = ("-is_system", "code")

    fieldsets = (
        (None, {"fields": ("id", "code", "name", "description")}),
        (
            _("Portée & système"),
            {"fields": ("scope", "tenant", "is_system")},
        ),
        (
            _("Audit"),
            {"classes": ("collapse",), "fields": ("created_at", "updated_at")},
        ),
    )

    @admin.display(description=_("Nom"))
    def name_display(self, obj):
        if isinstance(obj.name, dict):
            return obj.name.get("fr") or obj.name.get("ar") or obj.name.get("en") or "—"
        return str(obj.name)

    @admin.display(description=_("Permissions"))
    def permissions_count(self, obj):
        return obj.permissions.count()


@admin.register(RolePermission)
class RolePermissionAdmin(admin.ModelAdmin):
    list_display = ("role", "permission")
    list_filter = ("role",)
    search_fields = ("role__code", "permission__code")
    autocomplete_fields = ("role", "permission")
    readonly_fields = ("id", "created_at", "updated_at")


@admin.register(UserRole)
class UserRoleAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "role",
        "tenant",
        "branch",
        "is_active",
        "assigned_by",
        "created_at",
    )
    list_filter = ("is_active", "role__scope", "tenant", "branch")
    search_fields = ("user__email", "role__code", "tenant__slug")
    readonly_fields = ("id", "created_at", "updated_at")
    autocomplete_fields = ("user", "role", "tenant", "branch", "assigned_by")
    ordering = ("-created_at",)


@admin.register(UserPermissionOverride)
class UserPermissionOverrideAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "permission",
        "tenant",
        "branch",
        "effect",
        "created_at",
    )
    list_filter = ("effect", "tenant", "branch", "permission__module")
    search_fields = ("user__email", "permission__code")
    readonly_fields = ("id", "created_at", "updated_at")
    autocomplete_fields = ("user", "permission", "tenant", "branch")
    ordering = ("-created_at",)