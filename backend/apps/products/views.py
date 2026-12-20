"""ViewSets Product, ProductImage, BranchProductAvailability."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import BranchProductAvailability, Product, ProductImage
from .serializers import (
    BranchProductAvailabilityListSerializer,
    BranchProductAvailabilitySerializer,
    ProductImageListSerializer,
    ProductImageSerializer,
    ProductListSerializer,
    ProductSerializer,
)


# ---------------------------------------------------------------------------
# Product
# ---------------------------------------------------------------------------
class ProductViewSet(viewsets.ModelViewSet):
    """
    /api/v1/catalog/products/

    - `list` : paginé + filtrable (category, product_type, is_active, etc.)
    - `retrieve` : détail complet (images + variantes + dispo)
    - `publish` : activer la vente en ligne
    - `unpublish` : désactiver la vente en ligne
    - `images` : liste/création des images du produit
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("slug", "sku", "barcode", "name")
    filterset_fields = (
        "category",
        "product_type",
        "is_active",
        "is_featured",
        "is_available_online",
        "is_available_pos",
    )
    ordering_fields = ("base_price", "created_at", "preparation_time_minutes")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "products.view",
            "retrieve": "products.view",
            "create": "products.create",
            "update": "products.update",
            "partial_update": "products.update",
            "destroy": "products.delete",
            "publish": "products.publish",
            "unpublish": "products.publish",
            "images": "products.view",  # GET ; POST vérifie products.update
        }
        return mapping.get(self.action, "products.view")

    def get_serializer_class(self):
        if self.action == "list":
            return ProductListSerializer
        return ProductSerializer

    def get_queryset(self):
        qs = Product.objects.all()
        if self.action == "retrieve":
            qs = qs.prefetch_related(
                "images", "variants", "branch_availabilities"
            )
        return qs

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        """POST /api/v1/catalog/products/{id}/publish/"""
        product = self.get_object()
        if product.is_available_online:
            return Response(
                {"error": "Ce produit est déjà publié en ligne."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        Product.objects.filter(pk=product.pk).update(is_available_online=True)
        product.refresh_from_db()
        return Response(ProductSerializer(product, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def unpublish(self, request, pk=None):
        """POST /api/v1/catalog/products/{id}/unpublish/"""
        product = self.get_object()
        if not product.is_available_online:
            return Response(
                {"error": "Ce produit n'est pas publié en ligne."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        Product.objects.filter(pk=product.pk).update(is_available_online=False)
        product.refresh_from_db()
        return Response(ProductSerializer(product, context={"request": request}).data)

    @action(detail=True, methods=["get", "post"], url_path="images")
    def images(self, request, pk=None):
        """
        GET  /api/v1/catalog/products/{id}/images/ — liste
        POST /api/v1/catalog/products/{id}/images/ — ajouter (multipart)
        """
        product = self.get_object()

        if request.method == "GET":
            images = product.images.all()
            return Response(ProductImageListSerializer(images, many=True).data)

        # POST → vérifier permission products.update
        from apps.permissions.services import has_permission

        tenant = getattr(request, "tenant", None)
        tenant_id = tenant.id if tenant else None
        if not has_permission(
            request.user, "products.update", tenant_id=tenant_id
        ) and not getattr(request.user, "is_platform_admin", False):
            return Response(
                {"error": "Permission 'products.update' requise."},
                status=status.HTTP_403_FORBIDDEN,
            )

        data = request.data.copy()
        data["product"] = str(product.pk)
        serializer = ProductImageSerializer(
            data=data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# ProductImage (standalone)
# ---------------------------------------------------------------------------
class ProductImageViewSet(viewsets.ModelViewSet):
    """
    /api/v1/catalog/product-images/

    CRUD standalone sur les images (alternative à `/products/{id}/images/`).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("product", "is_primary")
    ordering_fields = ("product", "sort_order", "created_at")
    ordering = ("product", "sort_order")

    @property
    def required_permission(self):
        mapping = {
            "list": "products.view",
            "retrieve": "products.view",
            "create": "products.update",
            "update": "products.update",
            "partial_update": "products.update",
            "destroy": "products.update",
        }
        return mapping.get(self.action, "products.view")

    def get_serializer_class(self):
        if self.action == "list":
            return ProductImageListSerializer
        return ProductImageSerializer

    def get_queryset(self):
        return ProductImage.objects.select_related("product").all()


# ---------------------------------------------------------------------------
# BranchProductAvailability
# ---------------------------------------------------------------------------
class BranchProductAvailabilityViewSet(viewsets.ModelViewSet):
    """
    /api/v1/catalog/availabilities/

    CRUD sur les disponibilités produit/branche.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("branch", "product", "is_available")
    ordering_fields = ("branch", "product", "created_at")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "products.view",
            "retrieve": "products.view",
            "create": "products.update",
            "update": "products.update",
            "partial_update": "products.update",
            "destroy": "products.update",
        }
        return mapping.get(self.action, "products.view")

    def get_serializer_class(self):
        if self.action == "list":
            return BranchProductAvailabilityListSerializer
        return BranchProductAvailabilitySerializer

    def get_queryset(self):
        return BranchProductAvailability.objects.select_related(
            "branch", "product"
        ).all()