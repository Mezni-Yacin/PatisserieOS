"""ViewSets CashRegister et CashSession."""

from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import CashRegister, CashSession
from .serializers import (
    CashRegisterListSerializer,
    CashRegisterSerializer,
    CashSessionListSerializer,
    CashSessionSerializer,
    CloseSessionSerializer,
    OpenSessionSerializer,
)


# ---------------------------------------------------------------------------
# CashRegister
# ---------------------------------------------------------------------------
class CashRegisterViewSet(viewsets.ModelViewSet):
    """
    /api/v1/sales/cash-registers/

    - `list`/`retrieve` : caisses du tenant
    - `create`/`update`/`destroy` : gestion (permission `cash.manage`)
    - `open-session` : créer une session OPEN pour cette caisse (`cash.open`)
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("code", "name", "hardware_id")
    filterset_fields = ("branch", "is_active")
    ordering_fields = ("branch", "code", "created_at")
    ordering = ("branch", "code")

    @property
    def required_permission(self):
        mapping = {
            "list": "cash.view",
            "retrieve": "cash.view",
            "create": "cash.manage",
            "update": "cash.manage",
            "partial_update": "cash.manage",
            "destroy": "cash.manage",
            "open_session": "cash.open",
        }
        return mapping.get(self.action, "cash.view")

    def get_serializer_class(self):
        if self.action == "list":
            return CashRegisterListSerializer
        if self.action == "open_session":
            return OpenSessionSerializer
        return CashRegisterSerializer

    def get_queryset(self):
        return CashRegister.objects.select_related("branch").all()

    # ------------------------------------------------------------------ #
    #  open-session
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"], url_path="open-session")
    def open_session(self, request, pk=None):
        """POST /api/v1/sales/cash-registers/{id}/open-session/"""
        register = self.get_object()
        serializer = OpenSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if not register.is_active:
            return Response(
                {"error": "Cette caisse est inactive."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Vérifie qu'aucune session n'est déjà ouverte sur cette caisse
        already_open = CashSession.unscoped_objects.filter(
            cash_register_id=register.pk, status=CashSession.Status.OPEN
        ).exists()
        if already_open:
            return Response(
                {"error": "Cette caisse a déjà une session ouverte."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        session = CashSession.objects.create(
            tenant_id=register.tenant_id,
            branch_id=register.branch_id,
            cash_register=register,
            opened_by=request.user,
            status=CashSession.Status.OPEN,
            opening_balance=serializer.validated_data["opening_balance"],
        )

        return Response(
            CashSessionSerializer(session, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------------------
# CashSession
# ---------------------------------------------------------------------------
class CashSessionViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    /api/v1/sales/cash-sessions/

    - `list`/`retrieve` : sessions du tenant
    - `close` : clôturer une session (OPEN → CLOSED via `session.close()`)
    - `POST`/`PATCH`/`DELETE` directs : ❌ 405 (création via `open-session`)
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("cash_register__code", "opened_by__email")
    filterset_fields = ("cash_register", "branch", "status", "opened_by")
    ordering_fields = ("opened_at", "closed_at")
    ordering = ("-opened_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "cash.view",
            "retrieve": "cash.view",
            "close": "cash.close",
        }
        return mapping.get(self.action, "cash.view")

    def get_serializer_class(self):
        if self.action == "list":
            return CashSessionListSerializer
        if self.action == "close":
            return CloseSessionSerializer
        return CashSessionSerializer

    def get_queryset(self):
        return CashSession.objects.select_related(
            "cash_register", "opened_by", "closed_by", "branch"
        ).all()

    # ------------------------------------------------------------------ #
    #  close
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        """POST /api/v1/sales/cash-sessions/{id}/close/"""
        session = self.get_object()
        serializer = CloseSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if session.status == CashSession.Status.CLOSED:
            return Response(
                {"error": "Cette session est déjà fermée."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Si expected_closing_balance fourni → update avant close
        if data.get("expected_closing_balance") is not None:
            session.expected_closing_balance = data["expected_closing_balance"]
        else:
            # Fallback pragmatique : expected = opening_balance
            # (le vrai calcul viendra côté service avec sum(payments))
            session.expected_closing_balance = session.opening_balance

        try:
            session.close(
                actual_closing_balance=data["actual_closing_balance"],
                closed_by=request.user,
                notes=data.get("notes", ""),
            )
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            CashSessionSerializer(session, context={"request": request}).data
        )