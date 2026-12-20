"""ViewSets Customization, CustomizationOption, ProductCustomization."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Customization, CustomizationOption, ProductCustomization
from .serializers import (
    CustomizationListSerializer,
    CustomizationOptionListSerializer,
    CustomizationOptionSerializer,
    CustomizationSerializer,
    ProductCustomizationListSerializer,
    ProductCustomizationSerializer,
)


# ---------------------------------------------------------------------------
# Customization
# ---------------------------------------------------------------------------
class CustomizationViewSet(viewsets.ModelViewSet):
    """
    /api/v1/catalog/customizations/

    CRUD complet scopé tenant.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("name",)
    filterset_fields = ("input_type", "is_required", "is_active")
    ordering_fields = ("sort_order", "created_at")
    ordering = ("sort_order", "created_at")

    @property
    def required_permission(self):
        mapping = {
            "list": "customizations.view",
            "retrieve": "customizations.view",
            "create": "customizations.create",
            "update": "customizations.update",
            "partial_update": "customizations.update",
            "destroy": "customizations.delete",
        }
        return mapping.get(self.action, "customizations.view")

    def get_serializer_class(self):
        if self.action == "list":
            return CustomizationListSerializer
        return CustomizationSerializer

    def get_queryset(self):
        return Customization.objects.all()


# ---------------------------------------------------------------------------
# CustomizationOption
# ---------------------------------------------------------------------------
class CustomizationOptionViewSet(viewsets.ModelViewSet):
    """
    /api/v1/catalog/customization-options/

    - `list`/`retrieve` : options des groupes du tenant
    - `create`/`update`/`destroy` : CRUD
    - `set_default` : définir l'option par défaut d'un groupe
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("name",)
    filterset_fields = ("customization", "is_default", "is_active")
    ordering_fields = ("customization", "sort_order", "created_at")
    ordering = ("customization", "sort_order")

    @property
    def required_permission(self):
        mapping = {
            "list": "customizations.view",
            "retrieve": "customizations.view",
            "create": "customizations.create",
            "update": "customizations.update",
            "partial_update": "customizations.update",
            "destroy": "customizations.delete",
            "set_default": "customizations.update",
        }
        return mapping.get(self.action, "customizations.view")

    def get_serializer_class(self):
        if self.action == "list":
            return CustomizationOptionListSerializer
        return CustomizationOptionSerializer

    def get_queryset(self):
        return CustomizationOption.objects.select_related("customization").all()

    @action(detail=True, methods=["post"], url_path="set-default")
    def set_default(self, request, pk=None):
        """POST /api/v1/catalog/customization-options/{id}/set-default/"""
        option = self.get_object()

        if option.is_default:
            return Response(
                {"error": "Cette option est déjà par défaut."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not option.is_active:
            return Response(
                {"error": "Une option inactive ne peut pas être par défaut."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Désactiver l'ancienne default du même groupe
        CustomizationOption.unscoped_objects.filter(
            customization_id=option.customization_id,
            is_default=True,
        ).exclude(pk=option.pk).update(is_default=False)

        # Activer la nouvelle
        CustomizationOption.unscoped_objects.filter(pk=option.pk).update(
            is_default=True
        )
        option.refresh_from_db()
        return Response(
            CustomizationOptionSerializer(option, context={"request": request}).data
        )


# ---------------------------------------------------------------------------
# ProductCustomization
# ---------------------------------------------------------------------------
class ProductCustomizationViewSet(viewsets.ModelViewSet):
    """
    /api/v1/catalog/product-customizations/

    Liaisons Produit ↔ Groupe. Unique par (product, customization).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("product", "customization")
    ordering_fields = ("product", "sort_order", "created_at")
    ordering = ("product", "sort_order")

    @property
    def required_permission(self):
        mapping = {
            "list": "customizations.view",
            "retrieve": "customizations.view",
            "create": "customizations.create",
            "update": "customizations.update",
            "partial_update": "customizations.update",
            "destroy": "customizations.delete",
        }
        return mapping.get(self.action, "customizations.view")

    def get_serializer_class(self):
        if self.action == "list":
            return ProductCustomizationListSerializer
        return ProductCustomizationSerializer

    def get_queryset(self):
        return ProductCustomization.objects.select_related(
            "product", "customization"
        ).all()