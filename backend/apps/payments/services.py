"""Service paiement — enregistrement, transitions, cohérence Order/POS/Sub."""

import logging
from decimal import Decimal
from typing import Optional

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.exceptions import PaymentError

logger = logging.getLogger(__name__)

ZERO = Decimal("0.000")


class PaymentService:
    """Opérations métier sur les paiements."""

    # ------------------------------------------------------------------ #
    #  Enregistrement
    # ------------------------------------------------------------------ #
    @classmethod
    def record_payment(
        cls,
        *,
        tenant_id,
        amount: Decimal,
        payment_method: str,
        source_type: str,  # "order" | "pos_sale" | "subscription"
        order=None,
        pos_sale=None,
        subscription=None,
        provider: str = "",
        provider_reference: str = "",
        currency: str = "TND",
        status: str = "paid",
        idempotency_key: Optional[str] = None,
        raw_metadata: Optional[dict] = None,
        paid_at=None,
    ):
        """
        Enregistre un paiement et met à jour le statut de paiement de la source.

        - Idempotent via `idempotency_key`.
        - Verrouille l'`Order` (si source=order).
        - Met à jour `Order.payment_status` selon le cumul des `PAID`.
        - Lève `PaymentError` si incohérence (montant, statut).

        `status` accepté à la création : "pending", "authorized", "paid", "failed".
        """
        from apps.payments.models import Payment

        if amount <= ZERO:
            raise PaymentError("Le montant doit être strictement positif.")

        # --- 1. Idempotence ----------------------------------------
        if idempotency_key:
            existing = Payment.unscoped_objects.filter(
                tenant_id=tenant_id,
                idempotency_key=idempotency_key,
            ).first()
            if existing:
                logger.info("Idempotence paiement : %s déjà existant", existing.pk)
                return existing

        with transaction.atomic():
            # --- 2. Validation de la source ------------------------
            source_count = sum(
                x is not None for x in (order, pos_sale, subscription)
            )
            if source_count != 1:
                raise PaymentError(
                    "Un paiement doit cibler exactement une source."
                )

            # --- 3. Verrou de la source (si Order) ------------------
            if order is not None:
                from apps.orders.models import Order
                order = Order.unscoped_objects.select_for_update().get(pk=order.pk)

                if order.tenant_id != tenant_id:
                    raise PaymentError("Le tenant du paiement ne correspond pas.")

            # --- 4. Création du Payment ----------------------------
            # ✅ FIX — auto-génère paid_at si status="paid" et paid_at absent
            final_paid_at = None
            if status == "paid":
                final_paid_at = paid_at or timezone.now()

            payment = Payment.objects.create(
                tenant_id=tenant_id,
                order=order,
                pos_sale=pos_sale,
                subscription=subscription,
                amount=amount,
                payment_method=payment_method,
                provider=provider,
                provider_reference=provider_reference,
                currency=currency,
                status=status,
                idempotency_key=idempotency_key,
                raw_metadata=raw_metadata or {},
                paid_at=final_paid_at,
            )

            # --- 5. Mise à jour source (si Order) ------------------
            if order is not None and status == "paid":
                cls._update_order_payment_status(order)

            logger.info(
                "Paiement %s créé : %s TND (%s) sur %s",
                payment.pk, amount, payment_method, source_type,
            )
            return payment

    # ------------------------------------------------------------------ #
    #  Transitions
    # ------------------------------------------------------------------ #
    @classmethod
    def mark_paid(cls, payment, *, paid_at=None):
        """Fait passer un paiement à PAID et met à jour la source."""
        from apps.payments.models import Payment

        if payment.status == Payment.Status.PAID:
            return payment
        if payment.status not in (
            Payment.Status.PENDING,
            Payment.Status.AUTHORIZED,
        ):
            raise PaymentError(
                f"Transition impossible : {payment.status} → paid."
            )

        with transaction.atomic():
            locked = Payment.unscoped_objects.select_for_update().get(pk=payment.pk)
            locked.status = Payment.Status.PAID
            locked.paid_at = paid_at or timezone.now()
            locked.save(update_fields=["status", "paid_at", "updated_at"])

            if locked.order_id:
                from apps.orders.models import Order
                order = Order.unscoped_objects.get(pk=locked.order_id)
                cls._update_order_payment_status(order)

            payment.refresh_from_db()
            return payment

    # ------------------------------------------------------------------ #
    #  Helper : mise à jour Order.payment_status
    # ------------------------------------------------------------------ #
    @staticmethod
    def _update_order_payment_status(order):
        """Recalcule `Order.payment_status` selon le cumul des paiements PAID."""
        from apps.orders.models import Order
        from apps.payments.models import Payment

        total_paid = (
            Payment.unscoped_objects.filter(
                order_id=order.pk,
                status=Payment.Status.PAID,
            ).aggregate(total=__import__("django.db.models", fromlist=["Sum"]).Sum("amount"))["total"]
            or ZERO
        )

        if total_paid == ZERO:
            new_status = Order.PaymentStatus.UNPAID
        elif total_paid < order.grand_total:
            new_status = Order.PaymentStatus.PARTIALLY_PAID
        else:
            new_status = Order.PaymentStatus.PAID

        Order.unscoped_objects.filter(pk=order.pk).update(
            payment_status=new_status,
            deposit_paid=total_paid,
        )
        order.refresh_from_db()