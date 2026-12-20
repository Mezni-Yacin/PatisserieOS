"""ViewSets utilisateurs."""

from django.contrib.auth import get_user_model
from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .serializers import (
    ChangePasswordSerializer,
    UserCreateSerializer,
    UserListSerializer,
    UserReadSerializer,
    UserUpdateSerializer,
)

User = get_user_model()


class UserViewSet(viewsets.ModelViewSet):
    """
    /api/v1/crm/users/

    CRUD utilisateurs + actions :
      - `me` : profil courant (self)
      - `change-password` : changement de mot de passe
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("email", "first_name", "last_name", "phone")
    filterset_fields = ("is_active", "is_verified", "is_platform_admin")
    ordering_fields = ("created_at", "email", "last_name")
    ordering = ("-created_at",)

    # ------------------------------------------------------------------ #
    #  QuerySet
    # ------------------------------------------------------------------ #
    def get_queryset(self):
        """
        Tenant-scoping manuel : un user voit
          - lui-même,
          - les users ayant un UserRole actif dans le tenant courant.

        Un `is_platform_admin` voit tous les users.

        NOTE: `UserRole` étend `BaseModel` (pas `TenantAwareModel`), donc
        il n'a PAS `unscoped_objects`. On utilise `UserRole.objects` et on
        filtre `tenant_id` EXPLICITEMENT.
        """
        from apps.permissions.models import UserRole

        user = self.request.user
        tenant = getattr(self.request, "tenant", None)

        # 1. Platform admin → tous les users
        if getattr(user, "is_platform_admin", False):
            return User.objects.all()

        # 2. Pas de tenant → seulement self
        if tenant is None:
            return User.objects.filter(pk=user.pk)

        # 3. Tenant → self + users avec rôle actif dans ce tenant
        tenant_user_ids = (
            UserRole.objects
            .filter(tenant_id=tenant.id, is_active=True)
            .values_list("user_id", flat=True)
            .distinct()
        )
        return User.objects.filter(
            Q(pk=user.pk) | Q(pk__in=tenant_user_ids)
        )

    # ------------------------------------------------------------------ #
    #  Sérialisation
    # ------------------------------------------------------------------ #
    def get_serializer_class(self):
        if self.action == "list":
            return UserListSerializer
        if self.action == "create":
            return UserCreateSerializer
        if self.action in ("update", "partial_update"):
            return UserUpdateSerializer
        if self.action == "change_password":
            return ChangePasswordSerializer
        return UserReadSerializer

    # ------------------------------------------------------------------ #
    #  RBAC par action
    # ------------------------------------------------------------------ #
    @property
    def required_permission(self):
        mapping = {
            "list": "accounts.view",
            "retrieve": "accounts.view",
            "create": "accounts.create",
            "update": "accounts.update",
            "partial_update": "accounts.update",
            "destroy": "accounts.delete",
            "me": "accounts.view",
            "change_password": "accounts.update",
        }
        return mapping.get(self.action, "accounts.view")

    # ------------------------------------------------------------------ #
    #  Actions
    # ------------------------------------------------------------------ #
    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated])
    def me(self, request):
        """GET /api/v1/crm/users/me/ — profil de l'utilisateur courant."""
        return Response(UserReadSerializer(request.user).data)

    @action(detail=True, methods=["post"], url_path="change-password")
    def change_password(self, request, pk=None):
        """
        POST /api/v1/crm/users/{id}/change-password/

        - Si l'appelant est l'utilisateur cible → `old_password` requis.
        - Sinon → admin (permission `accounts.change_password`).
        """
        target = self.get_object()
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        old_password = serializer.validated_data.get("old_password")
        new_password = serializer.validated_data["new_password"]

        is_self = request.user.pk == target.pk

        if is_self:
            # Changement de son propre mot de passe → ancien requis
            if not old_password:
                return Response(
                    {"error": "Le mot de passe actuel est obligatoire."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not target.check_password(old_password):
                return Response(
                    {"error": "Mot de passe actuel incorrect."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            # Changement par un admin → permission explicite requise
            from apps.permissions.services import has_permission

            tenant = getattr(request, "tenant", None)
            tenant_id = tenant.id if tenant else None
            if not has_permission(
                request.user, "accounts.change_password", tenant_id=tenant_id
            ) and not getattr(request.user, "is_platform_admin", False):
                return Response(
                    {"error": "Permission 'accounts.change_password' requise."},
                    status=status.HTTP_403_FORBIDDEN,
                )

        target.set_password(new_password)
        target.save(update_fields=["password", "updated_at"])

        return Response(
            {"status": "ok", "message": "Mot de passe mis à jour."},
            status=status.HTTP_200_OK,
        )