from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel


class ReportExport(TenantAwareModel):
    """Export asynchrone (PDF/CSV/Excel) généré par Celery."""

    class ReportType(models.TextChoices):
        SALES = "sales", _("Ventes globales")
        VAT = "vat", _("Déclaration TVA")
        INVENTORY = "inventory", _("État des stocks")
        CASH_SESSIONS = "cash_sessions", _("Clôtures de caisse")
        PRODUCTION = "production", _("Production laboratoire")

    class ExportFormat(models.TextChoices):
        PDF = "pdf", "PDF"
        CSV = "csv", "CSV"
        XLSX = "xlsx", _("Excel (XLSX)")

    class Status(models.TextChoices):
        PENDING = "pending", _("En attente")
        PROCESSING = "processing", _("En cours")
        READY = "ready", _("Prêt")
        FAILED = "failed", _("Échoué")

    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="report_exports",
        verbose_name=_("Succursale"),
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="report_exports",
        verbose_name=_("Demandé par"),
    )
    report_type = models.CharField(
        _("Type de rapport"),
        max_length=30,
        choices=ReportType.choices,
    )
    export_format = models.CharField(
        _("Format d'export"),
        max_length=10,
        choices=ExportFormat.choices,
        default=ExportFormat.PDF,
    )
    period_start = models.DateField(_("Début de période"))
    period_end = models.DateField(_("Fin de période"))
    status = models.CharField(
        _("Statut"),
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    file = models.FileField(
        _("Fichier"),
        upload_to="reports/exports/",
        null=True,
        blank=True,
    )
    error_message = models.TextField(_("Message d'erreur"), blank=True)

    class Meta:
        db_table = "reports_export"
        verbose_name = _("Export de rapport")
        verbose_name_plural = _("Exports de rapports")
        ordering = ("-created_at",)
        indexes = [
            models.Index(
                fields=["tenant", "status"],
                name="rpt_exp_tnt_status_idx",     # 22 car.
            ),
            models.Index(
                fields=["tenant", "report_type"],
                name="rpt_exp_tnt_type_idx",       # 21 car.
            ),
            models.Index(
                fields=["period_start", "period_end"],
                name="rpt_exp_period_idx",         # 19 car.
            ),
        ]
        constraints = [
            models.CheckConstraint(
                check=models.Q(period_end__gte=models.F("period_start")),
                name="rpt_exp_period_valid",       # 19 car. (ancien était 25, OK, mais raccourci)
            ),
        ]

    def __str__(self) -> str:
        return (
            f"{self.get_report_type_display()} "
            f"({self.get_export_format_display()}) "
            f"[{self.get_status_display()}]"
        )

    def clean(self) -> None:
        """Validation métier complémentaire (utile pour l'admin / forms)."""
        super().clean()
        if self.period_start and self.period_end and self.period_end < self.period_start:
            raise ValidationError(
                {"period_end": _("La date de fin doit être postérieure ou égale à la date de début.")}
            )

    @property
    def is_ready(self) -> bool:
        return self.status == self.Status.READY and bool(self.file)