"""URLs RBAC."""

from rest_framework.routers import DefaultRouter

from .views import (
    PermissionViewSet,
    RoleViewSet,
    UserPermissionOverrideViewSet,
    UserRoleViewSet,
)


router = DefaultRouter()
router.register("permissions", PermissionViewSet, basename="permission")
router.register("roles", RoleViewSet, basename="role")
router.register("user-roles", UserRoleViewSet, basename="user-role")
router.register(
    "user-overrides",
    UserPermissionOverrideViewSet,
    basename="user-override",
)

urlpatterns = router.urls