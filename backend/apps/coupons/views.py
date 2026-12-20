"""ViewSets Coupon."""

from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Coupon
from .serializers import CouponListSerializer, CouponSerializer


class CouponViewSet(viewsets.ModelViewSet):
    """
    /api/v1/marketing/coupons/

    CRUD sur les coupons + action `currently-active`.

    Permissions :
      - `coupons.view`   : list / retrieve / currently-active
      - `coupons.manage` : create / update / delete
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("is_active", "discount_type")
    ordering_fields = ("created_at", "starts_at", "ends_at")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "coupons.view",
            "retrieve": "coupons.view",
            "create": "coupons.manage",
            "update": "coupons.manage",
            "partial_update": "coupons.manage",
            "destroy": "coupons.manage",
            "currently_active": "coupons.view",
        }
        return mapping.get(self.action, "coupons.view")

    def get_serializer_class(self):
        if self.action == "list":
            return CouponListSerializer
        return CouponSerializer

    def get_queryset(self):
        return Coupon.objects.select_related("promotion").all()

    # ------------------------------------------------------------------ #
    # Action : coupons actuellement valides
    # ------------------------------------------------------------------ #
    @action(detail=False, methods=["get"], url_path="currently-active")
    def currently_active(self, request):
        """
        GET /api/v1/marketing/coupons/currently-active/

        Filtre : is_active=True AND starts_at <= now < ends_at.
        (Le flag `is_exhausted` reste visible dans la réponse.)
        """
        now = timezone.now()
        qs = self.get_queryset().filter(
            is_active=True,
            starts_at__lte=now,
            ends_at__gt=now,
        )
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = CouponListSerializer(
                page, many=True, context={"request": request}
            )
            return self.get_paginated_response(serializer.data)
        serializer = CouponListSerializer(
            qs, many=True, context={"request": request}
        )
        return Response(serializer.data)