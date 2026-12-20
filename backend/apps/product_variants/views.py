"""ViewSets ProductVariant."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import ProductVariant
from .serializers import ProductVariantListSerializer, ProductVariantSerializer


class ProductVariantViewSet(viewsets.ModelViewSet):
    """
    /api/v1/catalog/variants/

    - `list`/`retrieve` : variantes du tenant courant
    - `create`/`update`/`destroy` : CRUD (products.* perms)
    - `set_default` : définir la variante par défaut d'un produit
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("sku", "barcode", "name")
    filterset_fields = ("product", "is_default", "is_active")
    ordering_fields = ("product", "price", "created_at")
    ordering = ("product", "-created_at")

    @property
    def required_permission(self):
        mapping = {
            "list": "variants.view",
            "retrieve": "variants.view",
            "create": "variants.create",
            "update": "variants.update",
            "partial_update": "variants.update",
            "destroy": "variants.delete",
            "set_default": "variants.update",
        }
        return mapping.get(self.action, "variants.view")

    def get_serializer_class(self):
        if self.action == "list":
            return ProductVariantListSerializer
        return ProductVariantSerializer

    def get_queryset(self):
        return ProductVariant.objects.select_related("product").all()

    # ------------------------------------------------------------------ #
    #  Actions
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"], url_path="set-default")
    def set_default(self, request, pk=None):
        """POST /api/v1/catalog/variants/{id}/set-default/"""
        variant = self.get_object()

        if variant.is_default:
            return Response(
                {"error": "Cette variante est déjà par défaut."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not variant.is_active:
            return Response(
                {"error": "Une variante inactive ne peut pas être par défaut."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Désactiver l'ancienne par défaut du même produit
        ProductVariant.unscoped_objects.filter(
            product_id=variant.product_id,
            is_default=True,
        ).exclude(pk=variant.pk).update(is_default=False)

        # Activer la nouvelle
        ProductVariant.unscoped_objects.filter(pk=variant.pk).update(
            is_default=True
        )
        variant.refresh_from_db()
        return Response(
            ProductVariantSerializer(variant, context={"request": request}).data
        )