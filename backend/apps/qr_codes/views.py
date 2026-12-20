"""ViewSets QRCode."""

from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import QRCode
from .serializers import QRCodeListSerializer, QRCodeSerializer


class QRCodeViewSet(viewsets.ModelViewSet):
    """
    /api/v1/marketing/qr-codes/

    CRUD sur les QR codes + action `scan`.

    Permissions :
      - `qr_codes.view`   : list / retrieve / scan
      - `qr_codes.manage` : create / update / delete
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("qr_type", "is_active", "branch", "product")
    ordering_fields = ("created_at", "scan_count")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "qr_codes.view",
            "retrieve": "qr_codes.view",
            "create": "qr_codes.manage",
            "update": "qr_codes.manage",
            "partial_update": "qr_codes.manage",
            "destroy": "qr_codes.manage",
            "scan": "qr_codes.view",
        }
        return mapping.get(self.action, "qr_codes.view")

    def get_serializer_class(self):
        if self.action == "list":
            return QRCodeListSerializer
        return QRCodeSerializer

    def get_queryset(self):
        return QRCode.objects.select_related("branch", "product").all()

    # ------------------------------------------------------------------ #
    # Action : scan (incrémente atomiquement scan_count)
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def scan(self, request, pk=None):
        """
        POST /api/v1/marketing/qr-codes/{id}/scan/

        Incrémente `scan_count` de façon atomique (F + 1 côté DB).
        Retourne l'id, le code et le nouveau compteur.

        NOTE : dans un vrai flux client, cet endpoint devrait être public
        (scan par un client sans login). Ici on le laisse authentifié pour
        rester cohérent avec le reste du viewset — à exposer publiquement
        via une route dédiée si nécessaire.
        """
        qr = self.get_object()
        qr.record_scan()
        qr.refresh_from_db()
        return Response({
            "id": str(qr.id),
            "code": qr.code,
            "scan_count": qr.scan_count,
        })