"""ViewSets Loyalty : Program, Account, Transaction."""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess
from apps.core.exceptions import BusinessError

from .models import LoyaltyAccount, LoyaltyProgram, LoyaltyTransaction
from .serializers import (
    LoyaltyAccountListSerializer,
    LoyaltyAccountSerializer,
    LoyaltyProgramListSerializer,
    LoyaltyProgramSerializer,
    LoyaltyTransactionListSerializer,
    LoyaltyTransactionSerializer,
    RedeemPointsSerializer,
)
from .services import LoyaltyService


# ---------------------------------------------------------------------------
# LoyaltyProgram
# ---------------------------------------------------------------------------
class LoyaltyProgramViewSet(viewsets.ModelViewSet):
    """
    /api/v1/marketing/loyalty-programs/

    CRUD sur le programme de fidélité du tenant (un seul par tenant).

    Permissions :
      - `loyalty.view`   : list / retrieve
      - `loyalty.manage` : create / update / delete
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("is_active",)
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "loyalty.view",
            "retrieve": "loyalty.view",
            "create": "loyalty.manage",
            "update": "loyalty.manage",
            "partial_update": "loyalty.manage",
            "destroy": "loyalty.manage",
        }
        return mapping.get(self.action, "loyalty.view")

    def get_serializer_class(self):
        if self.action == "list":
            return LoyaltyProgramListSerializer
        return LoyaltyProgramSerializer

    def get_queryset(self):
        return LoyaltyProgram.objects.all()


# ---------------------------------------------------------------------------
# LoyaltyAccount
# ---------------------------------------------------------------------------
class LoyaltyAccountViewSet(viewsets.ReadOnlyModelViewSet):
    """
    /api/v1/marketing/loyalty-accounts/

    - `list` / `retrieve` : consultation des comptes
    - `redeem` : action POST pour consommer des points via
      `LoyaltyService.redeem_points()` (transaction atomique + lock).

    Permissions :
      - `loyalty.view`   : list / retrieve
      - `loyalty.redeem` : redeem
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("tier", "customer")
    ordering_fields = ("created_at", "points_balance", "lifetime_points")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "loyalty.view",
            "retrieve": "loyalty.view",
            "redeem": "loyalty.redeem",
        }
        return mapping.get(self.action, "loyalty.view")

    def get_serializer_class(self):
        if self.action == "redeem":
            return RedeemPointsSerializer
        if self.action == "list":
            return LoyaltyAccountListSerializer
        return LoyaltyAccountSerializer

    def get_queryset(self):
        return LoyaltyAccount.objects.select_related("customer").all()

    # ------------------------------------------------------------------ #
    # Action : consommer des points
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def redeem(self, request, pk=None):
        """
        POST /api/v1/marketing/loyalty-accounts/{id}/redeem/

        Body : {"points": <int>, "description": "<optional>"}

        Délègue au service qui :
          - verrouille le compte (select_for_update)
          - vérifie le programme actif + min_redeem_points
          - crée la transaction REDEEM
          - met à jour points_balance (F - N)
        """
        account = self.get_object()
        serializer = RedeemPointsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            tx = LoyaltyService.redeem_points(
                account=account,
                points=serializer.validated_data["points"],
                description=serializer.validated_data.get("description", ""),
            )
        except BusinessError as e:
            return Response(
                {"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST
            )
        except DjangoValidationError as e:
            return Response(
                {"detail": e.messages if hasattr(e, "messages") else str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        account.refresh_from_db()
        return Response(
            {
                "account": LoyaltyAccountSerializer(
                    account, context={"request": request}
                ).data,
                "transaction": LoyaltyTransactionSerializer(
                    tx, context={"request": request}
                ).data,
            }
        )


# ---------------------------------------------------------------------------
# LoyaltyTransaction
# ---------------------------------------------------------------------------
class LoyaltyTransactionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    /api/v1/marketing/loyalty-transactions/

    Historique en lecture seule — toute écriture passe par
    `LoyaltyService._record_transaction()`.

    Permissions : `loyalty.view`.
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("transaction_type", "account", "order")
    ordering_fields = ("created_at", "points_delta")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "loyalty.view",
            "retrieve": "loyalty.view",
        }
        return mapping.get(self.action, "loyalty.view")

    def get_serializer_class(self):
        if self.action == "list":
            return LoyaltyTransactionListSerializer
        return LoyaltyTransactionSerializer

    def get_queryset(self):
        return LoyaltyTransaction.objects.select_related(
            "account", "account__customer", "order"
        ).all()