"""ViewSets ReportExport."""

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import ReportExport
from .serializers import (
    ReportExportListSerializer,
    ReportExportSerializer,
)


class ReportExportViewSet(viewsets.ModelViewSet):
    """
    /api/v1/reports/report-exports/

    - `list` / `retrieve` : consultation des exports du tenant
    - `create` : demande un nouvel export (status=PENDING, Celery génère)
    - `destroy` : suppression d'un export (nettoyage)
    - `download` : retourne l'URL du fichier si `status=ready`

    Permissions :
      - `reports.view`   : list / retrieve / download
      - `reports.manage` : create / update / delete
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("status", "report_type", "export_format", "branch")
    ordering_fields = ("created_at", "period_start", "period_end")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "reports.view",
            "retrieve": "reports.view",
            "create": "reports.manage",
            "update": "reports.manage",
            "partial_update": "reports.manage",
            "destroy": "reports.manage",
            "download": "reports.view",
        }
        return mapping.get(self.action, "reports.view")

    def get_serializer_class(self):
        if self.action == "list":
            return ReportExportListSerializer
        return ReportExportSerializer

    def get_queryset(self):
        return ReportExport.objects.select_related(
            "branch", "requested_by"
        ).all()

    # ------------------------------------------------------------------ #
    # Action : télécharger le fichier généré
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        """
        GET /api/v1/reports/report-exports/{id}/download/

        Retourne :
          - 400 si l'export n'est pas encore prêt (`status != ready` ou
            fichier absent)
          - 200 avec `{id, file_url, report_type, export_format}` sinon
        """
        report = self.get_object()

        if report.status != ReportExport.Status.READY or not report.file:
            return Response(
                {"detail": "L'export n'est pas encore prêt."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            "id": str(report.id),
            "file_url": request.build_absolute_uri(report.file.url),
            "report_type": report.report_type,
            "export_format": report.export_format,
        })