"""ViewSets Promotion."""

from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Promotion
from .serializers import PromotionListSerializer, PromotionSerializer


class PromotionViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/promotions/

    CRUD sur les promotions + action `currently-active`.

    Permissions :
      - `promotions.view`   : list / retrieve / currently-active
      - `promotions.manage` : create / update / delete
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("is_active", "discount_type")
    ordering_fields = ("created_at", "starts_at", "ends_at")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "promotions.view",
            "retrieve": "promotions.view",
            "create": "promotions.manage",
            "update": "promotions.manage",
            "partial_update": "promotions.manage",
            "destroy": "promotions.manage",
            "currently_active": "promotions.view",
        }
        return mapping.get(self.action, "promotions.view")

    def get_serializer_class(self):
        if self.action == "list":
            return PromotionListSerializer
        return PromotionSerializer

    def get_queryset(self):
        # FIX: prefetch_related pour éviter N+1 sur les M2M.
        return Promotion.objects.prefetch_related(
            "applicable_categories", "applicable_products"
        ).all()

    # ------------------------------------------------------------------ #
    # Action : promotions actuellement valides
    # ------------------------------------------------------------------ #
    @action(detail=False, methods=["get"], url_path="currently-active")
    def currently_active(self, request):
        """
        GET /api/v1/ops/promotions/currently-active/

        Retourne les promotions actives ET dans leur fenêtre de validité :
            is_active=True AND starts_at <= now < ends_at
        """
        now = timezone.now()
        qs = self.get_queryset().filter(
            is_active=True,
            starts_at__lte=now,
            ends_at__gt=now,
        )
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = PromotionListSerializer(
                page, many=True, context={"request": request}
            )
            return self.get_paginated_response(serializer.data)
        serializer = PromotionListSerializer(
            qs, many=True, context={"request": request}
        )
        return Response(serializer.data)