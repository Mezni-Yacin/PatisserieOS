"""Service remboursement — création, validation, traitement."""

import logging
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.core.exceptions import RefundError

logger = logging.getLogger(__name__)

ZERO = Decimal("0.000")


class RefundService:
    """Opérations métier sur les remboursements."""

    # ------------------------------------------------------------------ #
    #  Création
    # ------------------------------------------------------------------ #
    @classmethod
    def create_refund(
        cls,
        *,
        payment,
        amount: Decimal,
        reason: str,
        reference: str = "",
    ):
        """
        Crée un remboursement en statut PENDING.

        - Verrou `Payment` (évite le double remboursement concurrent).
        - Valide `amount <= payment.amount` et cumul.
        """
        from apps.refunds.models import Refund

        if amount <= ZERO:
            raise RefundError("Le montant doit être strictement positif.")
        if not reason or not reason.strip():
            raise RefundError("Le motif est obligatoire.")

        with transaction.atomic():
            from apps.payments.models import Payment

            locked_payment = (
                Payment.unscoped_objects
                .select_for_update()
                .get(pk=payment.pk)
            )

            # Cumul des remboursements non rejetés
            existing_total = (
                Refund.unscoped_objects
                .filter(payment_id=locked_payment.pk)
                .exclude(status=Refund.Status.REJECTED)
                .aggregate(
                    total=__import__("django.db.models", fromlist=["Sum"]).Sum("amount")
                )["total"]
                or ZERO
            )

            if existing_total + amount > locked_payment.amount:
                raise RefundError(
                    f"Cumul des remboursements ({existing_total + amount} TND) "
                    f"dépasse le montant du paiement ({locked_payment.amount} TND)."
                )

            refund = Refund.objects.create(
                tenant_id=locked_payment.tenant_id,
                payment=locked_payment,
                order_id=locked_payment.order_id,
                amount=amount,
                reason=reason.strip(),
                reference=reference.strip(),
                status=Refund.Status.PENDING,
            )

            logger.info(
                "Remboursement %s créé : %s TND (payment=%s)",
                refund.pk, amount, locked_payment.pk,
            )
            return refund

    # ------------------------------------------------------------------ #
    #  Traitement
    # ------------------------------------------------------------------ #
    @classmethod
    def process_refund(cls, refund, *, processed_by=None):
        """Fait passer un remboursement de PENDING/APPROVED à COMPLETED."""
        from apps.refunds.models import Refund

        if refund.status == Refund.Status.COMPLETED:
            return refund
        if refund.status == Refund.Status.REJECTED:
            raise RefundError("Un remboursement rejeté ne peut pas être traité.")

        with transaction.atomic():
            locked = Refund.unscoped_objects.select_for_update().get(pk=refund.pk)
            if locked.status != Refund.Status.APPROVED:
                # PENDING → APPROVED → COMPLETED (auto-approve si PENDING)
                locked.status = Refund.Status.APPROVED
                locked.save(update_fields=["status", "updated_at"])

            locked.status = Refund.Status.COMPLETED
            locked.processed_by = processed_by
            locked.processed_at = timezone.now()
            locked.save(
                update_fields=["status", "processed_by", "processed_at", "updated_at"]
            )

            # Si le remboursement couvre tout le paiement → marquer REFUNDED
            cls._maybe_mark_payment_refunded(locked.payment)

            refund.refresh_from_db()
            return refund

    @classmethod
    def reject_refund(cls, refund, *, processed_by=None, reason: str = ""):
        """Rejette un remboursement (PENDING/APPROVED → REJECTED)."""
        from apps.refunds.models import Refund

        if refund.status == Refund.Status.COMPLETED:
            raise RefundError("Un remboursement complété ne peut pas être rejeté.")

        with transaction.atomic():
            locked = Refund.unscoped_objects.select_for_update().get(pk=refund.pk)
            locked.status = Refund.Status.REJECTED
            locked.processed_by = processed_by
            locked.processed_at = timezone.now()
            if reason:
                locked.reason = (locked.reason + f"\nRejet : {reason}").strip()
            locked.save(
                update_fields=[
                    "status", "processed_by", "processed_at", "reason", "updated_at"
                ]
            )
            refund.refresh_from_db()
            return refund

    # ------------------------------------------------------------------ #
    #  Helper
    # ------------------------------------------------------------------ #
    @staticmethod
    def _maybe_mark_payment_refunded(payment):
        """Si le cumul des COMPLETED >= amount → Payment.status = REFUNDED."""
        from apps.payments.models import Payment
        from apps.refunds.models import Refund

        total_refunded = (
            Refund.unscoped_objects
            .filter(payment_id=payment.pk, status=Refund.Status.COMPLETED)
            .aggregate(
                total=__import__("django.db.models", fromlist=["Sum"]).Sum("amount")
            )["total"]
            or ZERO
        )
        if total_refunded >= payment.amount:
            Payment.unscoped_objects.filter(pk=payment.pk).update(
                status=Payment.Status.REFUNDED
            )