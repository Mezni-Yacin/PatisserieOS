"""Service coupon — validation, calcul de remise, consommation."""

from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.core.exceptions import CouponInvalidError


ZERO = Decimal("0.000")
THREE = Decimal("0.001")


class CouponService:
    """Opérations métier sur les coupons."""

    # ------------------------------------------------------------------ #
    #  Validation
    # ------------------------------------------------------------------ #
    @staticmethod
    def validate(coupon, *, customer, subtotal: Decimal) -> None:
        """
        Valide qu'un coupon est applicable à un panier.

        Lève `CouponInvalidError` avec un message clair sinon.
        """
        now = timezone.now()

        if not coupon.is_active:
            raise CouponInvalidError("Ce coupon n'est pas actif.")

        if coupon.starts_at > now:
            raise CouponInvalidError("Ce coupon n'est pas encore valide.")

        if coupon.ends_at <= now:
            raise CouponInvalidError("Ce coupon a expiré.")

        if coupon.max_uses is not None and coupon.used_count >= coupon.max_uses:
            raise CouponInvalidError("Ce coupon a atteint sa limite d'utilisation.")

        if subtotal < coupon.min_order_amount:
            raise CouponInvalidError(
                f"Ce coupon exige un minimum de {coupon.min_order_amount} TND."
            )

        if customer is not None and coupon.max_uses_per_customer:
            used_by_customer = coupon.redemptions.filter(customer=customer).count()
            if used_by_customer >= coupon.max_uses_per_customer:
                raise CouponInvalidError(
                    "Vous avez déjà utilisé ce coupon le nombre maximum de fois."
                )

    # ------------------------------------------------------------------ #
    #  Calcul de la remise
    # ------------------------------------------------------------------ #
    @staticmethod
    def compute_discount(coupon, subtotal: Decimal) -> Decimal:
        """
        Calcule le montant de la remise (>= 0, <= subtotal).

        Ne lève PAS d'exception : retourne 0 si le seuil n'est pas atteint.
        """
        if coupon is None or subtotal <= ZERO:
            return ZERO

        if subtotal < coupon.min_order_amount:
            return ZERO

        if coupon.discount_type == "percentage":
            raw = subtotal * coupon.discount_value / Decimal("100")
            if coupon.max_discount_amount is not None:
                raw = min(raw, coupon.max_discount_amount)
        else:  # fixed_amount
            raw = coupon.discount_value

        # Ne jamais dépasser le sous-total
        raw = min(raw, subtotal)

        return raw.quantize(THREE, rounding=ROUND_HALF_UP)

    # ------------------------------------------------------------------ #
    #  Consommation (appelée par OrderService après création)
    # ------------------------------------------------------------------ #
    @staticmethod
    def redeem(
        coupon,
        *,
        customer,
        order,
        discount_applied: Decimal,
    ):
        """
        Enregistre l'utilisation d'un coupon.

        - Re-valide le coupon (verrou `select_for_update`).
        - Crée un `CouponRedemption`.
        - Incrémente `used_count` de manière atomique (`F + 1`).
        """
        from apps.coupons.models import Coupon, CouponRedemption

        with transaction.atomic():
            locked = (
                Coupon.unscoped_objects
                .select_for_update()
                .get(pk=coupon.pk)
            )
            # Re-validation après lock (évite les races)
            CouponService.validate(
                locked,
                customer=customer,
                subtotal=discount_applied,  # déjà validé en amont
            )

            CouponRedemption.objects.create(
                tenant_id=locked.tenant_id,
                coupon=locked,
                customer=customer,
                order=order,
                discount_applied=discount_applied,
            )

            Coupon.unscoped_objects.filter(pk=locked.pk).update(
                used_count=F("used_count") + 1
            )