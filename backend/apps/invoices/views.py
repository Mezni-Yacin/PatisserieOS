"""ViewSets Invoice."""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Invoice
from .serializers import (
    CancelInvoiceSerializer,
    InvoiceListSerializer,
    InvoiceSerializer,
    IssueInvoiceSerializer,
    format_model_error,
)


class InvoiceViewSet(viewsets.ModelViewSet):
    """
    /api/v1/finance/invoices/

    - `list` / `retrieve` : consultation des factures du tenant
    - `create` : crée en DRAFT (jamais ISSUED directement)
    - `destroy` : suppression (uniquement si DRAFT ou CANCELLED ? ici : any)
    - `issue` : DRAFT → ISSUED (sets `issued_at`, exige `issuer_tax_id`)
    - `cancel` : any → CANCELLED (sets `cancelled_at` + `cancelled_reason`)
    - `download` : retourne l'URL du PDF si `pdf_file` présent

    Permissions :
      - `invoices.view`   : list / retrieve / download
      - `invoices.manage` : create / update / delete / issue / cancel
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = (
        "status", "invoice_type", "branch", "order", "pos_sale", "subscription",
    )
    ordering_fields = ("created_at", "issued_at", "total_ttc")
    ordering = ("-issued_at", "-created_at")

    @property
    def required_permission(self):
        mapping = {
            "list": "invoices.view",
            "retrieve": "invoices.view",
            "create": "invoices.manage",
            "update": "invoices.manage",
            "partial_update": "invoices.manage",
            "destroy": "invoices.manage",
            "issue": "invoices.manage",
            "cancel": "invoices.manage",
            "download": "invoices.view",
        }
        return mapping.get(self.action, "invoices.view")

    def get_serializer_class(self):
        if self.action == "list":
            return InvoiceListSerializer
        if self.action == "issue":
            return IssueInvoiceSerializer
        if self.action == "cancel":
            return CancelInvoiceSerializer
        return InvoiceSerializer

    def get_queryset(self):
        return Invoice.objects.select_related(
            "branch", "order", "pos_sale", "subscription", "original_invoice"
        ).all()

    # ------------------------------------------------------------------ #
    # Action : émettre la facture (DRAFT → ISSUED)
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def issue(self, request, pk=None):
        """
        POST /api/v1/finance/invoices/{id}/issue/

        Body (optionnel) : {"issuer_tax_id": "..."}
        """
        invoice = self.get_object()

        if invoice.status != Invoice.Status.DRAFT:
            return Response(
                {
                    "detail": (
                        "Seule une facture en brouillon peut être émise. "
                        f"Statut actuel : {invoice.get_status_display()}."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = IssueInvoiceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        if "issuer_tax_id" in serializer.validated_data:
            invoice.issuer_tax_id = serializer.validated_data["issuer_tax_id"]

        invoice.status = Invoice.Status.ISSUED
        invoice.issued_at = timezone.now()

        try:
            invoice.save()
        except DjangoValidationError as e:
            return Response(
                format_model_error(e),
                status=status.HTTP_400_BAD_REQUEST,
            )

        invoice.refresh_from_db()
        return Response(
            InvoiceSerializer(invoice, context={"request": request}).data
        )

    # ------------------------------------------------------------------ #
    # Action : annuler (DRAFT/ISSUED → CANCELLED)
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """
        POST /api/v1/finance/invoices/{id}/cancel/

        Body : {"reason": "..."}
        """
        invoice = self.get_object()

        if invoice.status == Invoice.Status.CANCELLED:
            return Response(
                {"detail": "Cette facture est déjà annulée."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = CancelInvoiceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        invoice.status = Invoice.Status.CANCELLED
        invoice.cancelled_at = timezone.now()
        invoice.cancelled_reason = serializer.validated_data["reason"]

        try:
            invoice.save()
        except DjangoValidationError as e:
            return Response(
                format_model_error(e),
                status=status.HTTP_400_BAD_REQUEST,
            )

        invoice.refresh_from_db()
        return Response(
            InvoiceSerializer(invoice, context={"request": request}).data
        )

    # ------------------------------------------------------------------ #
    # Action : télécharger le PDF
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        """
        GET /api/v1/finance/invoices/{id}/download/

        Retourne 400 si aucun PDF n'est disponible, sinon l'URL absolue.
        """
        invoice = self.get_object()

        if not invoice.pdf_file:
            return Response(
                {"detail": "Aucun fichier PDF n'est disponible pour cette facture."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response({
            "id": str(invoice.id),
            "file_url": request.build_absolute_uri(invoice.pdf_file.url),
            "invoice_number": invoice.invoice_number,
        })