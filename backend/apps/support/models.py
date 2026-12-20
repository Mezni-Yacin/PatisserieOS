import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel


class SupportTicket(BaseModel):
    """Ticket d'assistance ouvert par une pâtisserie auprès du Super Admin PatisserieOS."""

    class Category(models.TextChoices):
        TECHNICAL = "technical", _("Technique")
        BILLING = "billing", _("Facturation / Abonnement")
        ONBOARDING = "onboarding", _("Accompagnement")
        FEATURE = "feature", _("Suggestion")

    class Priority(models.TextChoices):
        LOW = "low", _("Basse")
        MEDIUM = "medium", _("Moyenne")
        HIGH = "high", _("Haute")
        URGENT = "urgent", _("Urgente")

    class Status(models.TextChoices):
        OPEN = "open", _("Ouvert")
        IN_PROGRESS = "in_progress", _("En cours")
        WAITING_CUSTOMER = "waiting_customer", _("En attente client")
        RESOLVED = "resolved", _("Résolu")
        CLOSED = "closed", _("Fermé")

    tenant = models.ForeignKey(
        "tenants.Tenant",
        on_delete=models.CASCADE,
        related_name="support_tickets",
        verbose_name=_("Locataire"),
    )
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="support_tickets",
        verbose_name=_("Succursale"),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_support_tickets",
        verbose_name=_("Créé par"),
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_support_tickets",
        verbose_name=_("Assigné à"),
    )

    ticket_number = models.CharField(
        _("Numéro de ticket"),
        max_length=40,
        unique=True,
        editable=False,
    )
    subject = models.CharField(_("Sujet"), max_length=200)
    category = models.CharField(
        _("Catégorie"),
        max_length=20,
        choices=Category.choices,
        default=Category.TECHNICAL,
    )
    priority = models.CharField(
        _("Priorité"),
        max_length=20,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )
    status = models.CharField(
        _("Statut"),
        max_length=25,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )

    # Cycle de vie
    first_response_at = models.DateTimeField(_("Première réponse le"), null=True, blank=True)
    resolved_at = models.DateTimeField(_("Résolu le"), null=True, blank=True)
    closed_at = models.DateTimeField(_("Fermé le"), null=True, blank=True)
    last_message_at = models.DateTimeField(
        _("Dernier message le"),
        null=True,
        blank=True,
        db_index=True,
        help_text=_("Dénormalisé pour trier les tickets par activité récente."),
    )

    class Meta:
        db_table = "support_ticket"
        verbose_name = _("Ticket de support")
        verbose_name_plural = _("Tickets de support")
        ordering = ("-last_message_at", "-created_at")
        indexes = [
            models.Index(fields=["tenant", "status"],      name="stkt_tenant_status_idx"),
            models.Index(fields=["assigned_to", "status"], name="stkt_assignee_status_idx"),
            models.Index(fields=["priority", "status"],    name="stkt_priority_status_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.ticket_number} — {self.subject} [{self.get_status_display()}]"

    def save(self, *args, **kwargs):
        if not self.ticket_number:
            # Format : TKT-YYYYMMDD-XXXXXX (6 hex = ~16M combinaisons / jour)
            today = timezone.localdate().strftime("%Y%m%d")
            self.ticket_number = f"TKT-{today}-{uuid.uuid4().hex[:6].upper()}"
        return super().save(*args, **kwargs)

    def clean(self) -> None:
        super().clean()
        errors: dict[str, str] = {}

        if self.status == self.Status.RESOLVED and not self.resolved_at:
            errors["resolved_at"] = _("Un ticket résolu doit avoir une date de résolution.")
        if self.status == self.Status.CLOSED and not self.closed_at:
            errors["closed_at"] = _("Un ticket fermé doit avoir une date de fermeture.")
        if self.closed_at and self.resolved_at and self.closed_at < self.resolved_at:
            errors["closed_at"] = _("La fermeture ne peut précéder la résolution.")

        if errors:
            raise ValidationError(errors)

    @property
    def is_open(self) -> bool:
        return self.status in {self.Status.OPEN, self.Status.IN_PROGRESS, self.Status.WAITING_CUSTOMER}


class TicketMessage(BaseModel):
    """Message échangé sur un ticket de support."""

    ticket = models.ForeignKey(
        SupportTicket,
        on_delete=models.CASCADE,
        related_name="messages",
        verbose_name=_("Ticket"),
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="support_messages",
        verbose_name=_("Expéditeur"),
    )
    body = models.TextField(_("Contenu"))
    attachment = models.FileField(
        _("Pièce jointe"),
        upload_to="support/attachments/",
        null=True,
        blank=True,
    )
    is_internal_note = models.BooleanField(
        _("Note interne"),
        default=False,
        help_text=_("Si vrai, le message n'est pas visible du client."),
    )
    edited_at = models.DateTimeField(_("Édité le"), null=True, blank=True)

    class Meta:
        db_table = "support_ticket_message"
        verbose_name = _("Message de ticket")
        verbose_name_plural = _("Messages de ticket")
        ordering = ("created_at", "id")
        indexes = [
            # 30 car. exactement → on raccourcit à 27
            models.Index(fields=["ticket", "created_at"], name="stkm_ticket_created_idx"),
        ]

    def __str__(self) -> str:
        return f"Message #{self.pk} sur {self.ticket_id} par {self.sender_id}"

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        super().save(*args, **kwargs)
        if is_new:
            # Mise à jour dénormalisée du dernier message + première réponse
            ticket_updates = {"last_message_at": self.created_at}
            if (
                not self.is_internal_note
                and self.ticket.first_response_at is None
                and self.sender_id != self.ticket.created_by_id
            ):
                ticket_updates["first_response_at"] = self.created_at
            SupportTicket.objects.filter(pk=self.ticket_id).update(**ticket_updates)