"""ViewSets Review."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Review
from .serializers import (
    ReplyReviewSerializer,
    ReviewListSerializer,
    ReviewSerializer,
)


class ReviewViewSet(viewsets.ModelViewSet):
    """
    /api/v1/support/reviews/

    CRUD sur les avis clients + actions de modération.

    Permissions :
      - `reviews.view`   : list / retrieve
      - `reviews.manage` : create / update / delete / reply / approve / reject
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = (
        "is_approved", "is_verified_purchase", "rating",
        "product", "order", "customer",
    )
    ordering_fields = ("created_at", "rating")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "reviews.view",
            "retrieve": "reviews.view",
            "create": "reviews.manage",
            "update": "reviews.manage",
            "partial_update": "reviews.manage",
            "destroy": "reviews.manage",
            "reply": "reviews.manage",
            "approve": "reviews.manage",
            "reject": "reviews.manage",
        }
        return mapping.get(self.action, "reviews.view")

    def get_serializer_class(self):
        if self.action == "list":
            return ReviewListSerializer
        if self.action == "reply":
            return ReplyReviewSerializer
        return ReviewSerializer

    def get_queryset(self):
        return Review.objects.select_related(
            "customer", "product", "order"
        ).all()

    # ------------------------------------------------------------------ #
    # Action : répondre à un avis
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def reply(self, request, pk=None):
        """
        POST /api/v1/support/reviews/{id}/reply/

        Body : {"reply": "<message>"}

        Délègue à `Review.reply_to()` qui fixe `reply` + `replied_at`
        atomiquement et passe `full_clean()` (cohérence reply ↔ replied_at).
        """
        review = self.get_object()
        serializer = ReplyReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            review.reply_to(serializer.validated_data["reply"])
        except DjangoValidationError as e:
            return Response(
                {"detail": e.messages if hasattr(e, "messages") else str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        review.refresh_from_db()
        return Response(
            ReviewSerializer(review, context={"request": request}).data
        )

    # ------------------------------------------------------------------ #
    # Action : approuver
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """POST /api/v1/support/reviews/{id}/approve/"""
        review = self.get_object()
        review.is_approved = True
        review.save()
        return Response(
            ReviewSerializer(review, context={"request": request}).data
        )

    # ------------------------------------------------------------------ #
    # Action : rejeter (masquer)
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        """POST /api/v1/support/reviews/{id}/reject/"""
        review = self.get_object()
        review.is_approved = False
        review.save()
        return Response(
            ReviewSerializer(review, context={"request": request}).data
        )