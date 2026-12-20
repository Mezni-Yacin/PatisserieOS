"""ViewSets Cart, CartItem."""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess
from apps.branches.models import Branch

from .models import Cart, CartItem
from .serializers import (
    CartItemListSerializer,
    CartItemSerializer,
    CartListSerializer,
    CartSerializer,
)


class CartViewSet(viewsets.ModelViewSet):
    """
    /api/v1/sales/carts/

    - `list`/`retrieve` : paniers du tenant
    - `create` : créer un panier (branch obligatoire)
    - `my_cart` : panier actif du user courant (get or create)
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("session_key", "customer__email", "customer__phone")
    filterset_fields = ("branch", "customer", "coupon")
    ordering_fields = ("created_at", "expires_at")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "carts.view",
            "retrieve": "carts.view",
            "create": "carts.update",   # pas de carts.create dans le seed
            "update": "carts.update",
            "partial_update": "carts.update",
            "destroy": "carts.delete",
            "my_cart": "carts.update",
        }
        return mapping.get(self.action, "carts.view")

    def get_serializer_class(self):
        if self.action == "list":
            return CartListSerializer
        return CartSerializer

    def get_queryset(self):
        return Cart.objects.select_related("branch", "customer", "coupon").all()

    # ------------------------------------------------------------------ #
    #  my_cart : get or create user's active cart
    # ------------------------------------------------------------------ #
    @action(detail=False, methods=["get", "post"], url_path="my-cart")
    def my_cart(self, request):
        """
        GET  /api/v1/sales/carts/my-cart/?branch=<uuid>
        POST /api/v1/sales/carts/my-cart/  {"branch": "<uuid>"}
        """
        tenant = getattr(request, "tenant", None)
        if tenant is None:
            return Response(
                {"error": "Aucun tenant dans le contexte."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        branch_id = request.query_params.get("branch") or request.data.get("branch")
        if not branch_id:
            return Response(
                {"error": "Paramètre 'branch' requis (query ou body)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            branch = Branch.objects.get(pk=branch_id)
        except Branch.DoesNotExist:
            return Response(
                {"error": "Branche introuvable."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Profil Customer du user dans ce tenant
        customer = (
            request.user.customer_profiles.filter(tenant_id=tenant.id).first()
        )
        if customer is None:
            # Pas de profil → pas de panier possible → 404
            return Response(
                {"error": "Aucun panier : profil client introuvable."},
                status=status.HTTP_404_NOT_FOUND,
            )

        now = timezone.now()
        cart = (
            Cart.objects.filter(
                tenant_id=tenant.id,
                branch_id=branch.id,
                customer=customer,
            )
            .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
            .order_by("-created_at")
            .first()
        )

        if cart is None and request.method == "POST":
            cart = Cart.objects.create(
                tenant_id=tenant.id,
                branch=branch,
                customer=customer,
                expires_at=now + timedelta(hours=24),
            )

        if cart is None:
            return Response(
                {"error": "Aucun panier actif. Utilisez POST pour en créer un."},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(
            CartSerializer(cart, context={"request": request}).data
        )


class CartItemViewSet(viewsets.ModelViewSet):
    """
    /api/v1/sales/cart-items/

    CRUD sur les lignes de panier. Incrément automatique si
    (cart, product, variant) existe déjà.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("cart", "product", "variant")
    ordering_fields = ("cart", "created_at")
    ordering = ("cart", "-created_at")

    @property
    def required_permission(self):
        mapping = {
            "list": "carts.view",
            "retrieve": "carts.view",
            "create": "carts.update",
            "update": "carts.update",
            "partial_update": "carts.update",
            "destroy": "carts.delete",
        }
        return mapping.get(self.action, "carts.view")

    def get_serializer_class(self):
        if self.action == "list":
            return CartItemListSerializer
        return CartItemSerializer

    def get_queryset(self):
        return CartItem.objects.select_related(
            "cart", "product", "variant"
        ).all()