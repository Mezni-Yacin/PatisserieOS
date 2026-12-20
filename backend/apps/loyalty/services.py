"""Service fidélité — attribution et utilisation de points."""

import logging
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.exceptions import BusinessError

logger = logging.getLogger(__name__)


# Seuils de paliers (configurables plus tard via LoyaltyProgram)
TIER_THRESHOLDS = {
    "bronze": 0,
    "silver": 500,
    "gold": 2000,
    "vip": 5000,
}


class LoyaltyService:
    """Opérations métier sur la fidélité."""

    # ------------------------------------------------------------------ #
    #  Compte
    # ------------------------------------------------------------------ #
    @classmethod
    def get_or_create_account(cls, *, customer):
        """Récupère (ou crée) le compte de fidélité d'un client."""
        from apps.loyalty.models import LoyaltyAccount

        account, created = LoyaltyAccount.objects.get_or_create(
            tenant_id=customer.tenant_id,
            customer=customer,
            defaults={"points_balance": 0, "lifetime_points": 0, "tier": "bronze"},
        )
        if created:
            logger.info("Compte fidélité créé pour client %s", customer.pk)
        return account

    # ------------------------------------------------------------------ #
    #  Attribution
    # ------------------------------------------------------------------ #
    @classmethod
    def award_order_points(cls, order):
        """
        Attribue des points pour une commande payée.

        - Idempotent : si une transaction EARN existe déjà pour cette commande,
          retourne la transaction existante.
        - Calcule selon `tenant.loyalty_program.points_per_tnd`.
        """
        from apps.loyalty.models import LoyaltyProgram, LoyaltyTransaction

        # Programme actif ?
        program = (
            LoyaltyProgram.objects
            .filter(tenant_id=order.tenant_id, is_active=True)
            .first()
        )
        if program is None:
            return None

        # Idempotence
        existing = LoyaltyTransaction.unscoped_objects.filter(
            tenant_id=order.tenant_id,
            order_id=order.pk,
            transaction_type=LoyaltyTransaction.TransactionType.EARN,
        ).first()
        if existing:
            return existing

        # Calcul : points = (grand_total / 1000) * points_per_tnd
        # NOTE : points_per_tnd = "points gagnés par 1 000 TND dépensé"
        points = int(
            (order.grand_total / Decimal("1000")) * program.points_per_tnd
        )
        if points <= 0:
            return None

        account = cls.get_or_create_account(customer=order.customer)
        return cls._record_transaction(
            account=account,
            transaction_type=LoyaltyTransaction.TransactionType.EARN,
            points_delta=points,
            order=order,
            description=f"Commande {order.order_number}",
        )

    # ------------------------------------------------------------------ #
    #  Utilisation
    # ------------------------------------------------------------------ #
    @classmethod
    def redeem_points(cls, *, account, points: int, description: str = ""):
        """Utilise `points` depuis le compte."""
        from apps.loyalty.models import (
            LoyaltyProgram,
            LoyaltyTransaction,
        )

        if points <= 0:
            raise ValidationError("Le nombre de points doit être positif.")

        # Programme
        program = (
            LoyaltyProgram.objects
            .filter(tenant_id=account.tenant_id, is_active=True)
            .first()
        )
        if program is None:
            raise BusinessError("Aucun programme de fidélité actif.")

        if points < program.min_redeem_points:
            raise BusinessError(
                f"Minimum de {program.min_redeem_points} points pour utiliser."
            )

        return cls._record_transaction(
            account=account,
            transaction_type=LoyaltyTransaction.TransactionType.REDEEM,
            points_delta=-points,
            description=description or "Utilisation de points",
        )

    # ------------------------------------------------------------------ #
    #  Interne : écriture transactionnelle + mise à jour du compte
    # ------------------------------------------------------------------ #
    @classmethod
    def _record_transaction(
        cls,
        *,
        account,
        transaction_type: str,
        points_delta: int,
        order=None,
        pos_sale=None,
        description: str = "",
    ):
        from apps.loyalty.models import LoyaltyAccount, LoyaltyTransaction

        with transaction.atomic():
            locked = (
                LoyaltyAccount.unscoped_objects
                .select_for_update()
                .get(pk=account.pk)
            )

            new_balance = locked.points_balance + points_delta
            if new_balance < 0:
                raise BusinessError(
                    f"Solde insuffisant : {locked.points_balance} points disponibles."
                )

            tx = LoyaltyTransaction.objects.create(
                tenant_id=locked.tenant_id,
                account=locked,
                transaction_type=transaction_type,
                points_delta=points_delta,
                balance_after=new_balance,
                order=order,
                pos_sale=pos_sale,
                description=description[:255],
            )

            # Mise à jour atomique du compte
            update_fields = {"points_balance": new_balance}
            if transaction_type == LoyaltyTransaction.TransactionType.EARN and points_delta > 0:
                new_lifetime = locked.lifetime_points + points_delta
                update_fields["lifetime_points"] = new_lifetime
                update_fields["tier"] = cls._compute_tier(new_lifetime)

            LoyaltyAccount.unscoped_objects.filter(pk=locked.pk).update(**update_fields)

            account.refresh_from_db()
            return tx

    @staticmethod
    def _compute_tier(lifetime_points: int) -> str:
        if lifetime_points >= TIER_THRESHOLDS["vip"]:
            return "vip"
        if lifetime_points >= TIER_THRESHOLDS["gold"]:
            return "gold"
        if lifetime_points >= TIER_THRESHOLDS["silver"]:
            return "silver"
        return "bronze"