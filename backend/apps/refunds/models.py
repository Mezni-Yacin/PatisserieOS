"""Remboursements : Refund, remboursements partiels ou totaux."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
)
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


# FIX: transitions de statut autorisées pour un remboursement.
ALLOWED_REFUND_TRANSITIONS = {
    "pending": {"approved", "rejected"},
    "approved": {"completed", "rejected"},
    "completed": set(),   # état terminal
    "rejected": set(),    # état terminal
}


class Refund(TenantAwareModel):
    """Remboursement partiel ou total rattaché à un paiement."""

    class Status(models.TextChoices):
        PENDING = "pending", _("En attente")
        APPROVED = "approved", _("Approuvé")
        COMPLETED = "completed", _("Effectué")
        REJECTED = "rejected", _("Rejeté")

    payment = models.ForeignKey(
        "payments.Payment",
        on_delete=models.PROTECT,
        related_name="refunds",
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="refunds",
    )
    # FIX: borne max alignée avec DecimalField(12,3) — 999 999 999.999.
    # Le check "amount <= payment.amount" reste la vraie protection.
    amount = models.DecimalField(
        _("Montant remboursé (TND)"),
        max_digits=12,
        decimal_places=3,
        validators=[
            MinValueValidator(Decimal("0.001")),
            MaxValueValidator(Decimal("999999999.999")),
        ],
    )
    # FIX: raison bornée.
    reason = models.TextField(max_length=2000)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    reference = models.CharField(max_length=120, blank=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="processed_refunds",
    )
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "refunds_refund"
        verbose_name = _("Remboursement")
        verbose_name_plural = _("Remboursements")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            # FIX: une référence provider unique par (tenant, payment).
            models.UniqueConstraint(
                fields=["tenant", "payment", "reference"],
                condition=~Q(reference=""),
                name="unique_refund_reference_per_payment",
            ),
            # FIX: un remboursement COMPLETED doit avoir processed_at.
            models.CheckConstraint(
                check=(
                    Q(status="completed", processed_at__isnull=False)
                    | ~Q(status="completed")
                ),
                name="refund_completed_has_processed_at",
            ),
        ]
        indexes = [
            # FIX: requêtes fréquentes.
            models.Index(fields=["tenant", "payment"]),
            models.Index(fields=["tenant", "order"]),
            models.Index(fields=["tenant", "status"]),
        ]

    def __str__(self) -> str:
        return f"Refund {self.amount} TND [{self.status}]"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence payment ↔ tenant ------------------------------
        if self.payment_id and self.tenant_id:
            try:
                payment_tenant_id = self.payment.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"payment": _("Le paiement n'existe pas.")}
                )
            if payment_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"payment": _("Le paiement appartient à un autre tenant.")}
                )

        # --- 2. Cohérence order ↔ tenant --------------------------------
        if self.order_id and self.tenant_id:
            try:
                order_tenant_id = self.order.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"order": _("La commande n'existe pas.")}
                )
            if order_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"order": _("La commande appartient à un autre tenant.")}
                )

        # --- 3. Cohérence order ↔ payment.order -------------------------
        # FIX: si `order` est renseigné, il doit correspondre à la
        # commande source du paiement.
        if self.order_id and self.payment_id:
            try:
                payment_order_id = self.payment.order_id
            except ObjectDoesNotExist:
                payment_order_id = None
            if payment_order_id and payment_order_id != self.order_id:
                raise ValidationError(
                    {
                        "order": _(
                            "La commande ne correspond pas à la commande "
                            "source du paiement remboursé."
                        )
                    }
                )

        # --- 4. Montant <= montant du paiement -------------------------
        if self.payment_id and self.amount is not None:
            try:
                payment_amount = self.payment.amount
            except ObjectDoesNotExist:
                payment_amount = None
            if payment_amount is not None and self.amount > payment_amount:
                raise ValidationError(
                    {
                        "amount": _(
                            "Le montant remboursé (%(refund)s TND) ne peut "
                            "pas dépasser le montant du paiement "
                            "(%(payment)s TND)."
                        )
                        % {"refund": self.amount, "payment": payment_amount}
                    }
                )

        # --- 5. Cumul des remboursements <= montant du paiement --------
        # FIX: la somme des remboursements COMPLETED + APPROVED + le
        # nouveau remboursement ne doit pas dépasser le paiement.
        if (
            self.payment_id
            and self.amount is not None
            and self.status != self.Status.REJECTED
        ):
            try:
                payment_amount = self.payment.amount
            except ObjectDoesNotExist:
                payment_amount = None
            if payment_amount is not None:
                already_refunded = (
                    type(self)
                    .objects.filter(payment_id=self.payment_id)
                    .exclude(pk=self.pk)
                    .exclude(status=self.Status.REJECTED)
                    .aggregate(total=models.Sum("amount"))["total"]
                    or Decimal("0.000")
                )
                if already_refunded + self.amount > payment_amount:
                    raise ValidationError(
                        {
                            "amount": _(
                                "Le cumul des remboursements (déjà %(already)s "
                                "+ nouveau %(new)s) dépasserait le montant "
                                "du paiement (%(payment)s TND)."
                            )
                            % {
                                "already": already_refunded,
                                "new": self.amount,
                                "payment": payment_amount,
                            }
                        }
                    )

        # --- 6. Cohérence status ↔ processed_at / processed_by ---------
        if self.status == self.Status.COMPLETED and not self.processed_at:
            raise ValidationError(
                {
                    "processed_at": _(
                        "Un remboursement effectué doit avoir une date de "
                        "traitement."
                    )
                }
            )
        if (
            self.status in (self.Status.PENDING,)
            and self.processed_at
        ):
            raise ValidationError(
                {
                    "processed_at": _(
                        "Un remboursement en attente ne peut pas avoir de "
                        "date de traitement."
                    )
                }
            )

        # --- 7. processed_at dans le futur ------------------------------
        if self.processed_at and self.processed_at > timezone.now():
            raise ValidationError(
                {
                    "processed_at": _(
                        "La date de traitement ne peut pas être dans le futur."
                    )
                }
            )

        # --- 8. reason obligatoire -------------------------------------
        if not self.reason or not self.reason.strip():
            raise ValidationError(
                {"reason": _("La raison du remboursement est obligatoire.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation de la référence.
        if self.reference:
            self.reference = self.reference.strip()

        # FIX: assigner tenant_id depuis le contexte/paiement AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.payment_id:
            self.tenant_id = self.payment.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Machine à états
    # -----------------------------------------------------------------------
    def can_transition_to(self, new_status: str) -> bool:
        """FIX: vérifie qu'une transition de statut est autorisée."""
        return new_status in ALLOWED_REFUND_TRANSITIONS.get(self.status, set())

    def transition_to(
        self,
        new_status: str,
        *,
        processed_by=None,
        processed_at=None,
    ) -> None:
        """
        FIX: transition atomique avec gestion automatique de `processed_at`.

        À appeler depuis un service de remboursement, jamais directement en vue.
        """
        if not self.can_transition_to(new_status):
            raise ValidationError(
                _("Transition de remboursement invalide : %(current)s → %(new)s.")
                % {"current": self.status, "new": new_status}
            )

        self.status = new_status
        if new_status == self.Status.COMPLETED and not self.processed_at:
            self.processed_at = processed_at or timezone.now()
        if processed_by is not None:
            self.processed_by = processed_by

        self.full_clean()
        self.save()