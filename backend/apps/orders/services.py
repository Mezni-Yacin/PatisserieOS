"""Service commande — création depuis un panier, transitions, annulation."""

import logging
import uuid
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.exceptions import (
    BusinessError,
    CartEmptyError,
    CouponInvalidError,
    InvalidTransitionError,
    ProductUnavailableError,
)
from apps.coupons.services import CouponService

logger = logging.getLogger(__name__)

ZERO = Decimal("0.000")
THREE = Decimal("0.001")


class OrderService:
    """Opérations métier sur les commandes."""

    # ------------------------------------------------------------------ #
    #  Création depuis un panier
    # ------------------------------------------------------------------ #
    @classmethod
    def create_from_cart(
        cls,
        cart,
        *,
        source: str,
        order_type: str,
        scheduled_for=None,
        customer_notes: str = "",
        internal_notes: str = "",
        idempotency_key: Optional[str] = None,
        created_by=None,
    ):
        """
        Transforme un panier en commande.

        Étapes :
          1. Idempotence (retourne la commande existante si rejouée).
          2. Verrou du panier.
          3. Validation des lignes + calcul des montants.
          4. Application du coupon (si présent).
          5. Création de l'Order + OrderItems (snapshots).
          6. Consommation du coupon.
          7. Suppression du panier.

        Lève :
          - CartEmptyError : panier vide.
          - ProductUnavailableError : produit inactif / non vendable.
          - CouponInvalidError : coupon expiré / épuisé.
          - ValidationError : incohérence métier (dates, tenant, etc.).
        """
        from apps.carts.models import Cart
        from apps.orders.models import Order
        from apps.order_items.models import OrderItem
        from apps.tenants.models import Tenant

        with transaction.atomic():
            # --- 1. Idempotence ------------------------------------
            if idempotency_key:
                existing = Order.unscoped_objects.filter(
                    tenant_id=cart.tenant_id,
                    idempotency_key=idempotency_key,
                ).first()
                if existing:
                    logger.info(
                        "Idempotence : commande %s retournée pour clé %s",
                        existing.order_number, idempotency_key,
                    )
                    return existing

            # --- 2. Verrou du panier -------------------------------
            cart = (
                Cart.unscoped_objects
                .select_for_update()
                .get(pk=cart.pk)
            )

            # --- 3. Chargement des lignes --------------------------
            cart_items = list(
                cart.items
                .select_related("product", "variant")
                .all()
            )
            if not cart_items:
                raise CartEmptyError("Le panier est vide.")

            if not cart.customer_id:
                raise ValidationError(
                    "Le panier doit être associé à un client pour être commandé."
                )

            if not cart.branch_id:
                raise ValidationError(
                    "Le panier doit être associé à une succursale."
                )

            tenant = Tenant.objects.get(pk=cart.tenant_id)


            # --- 4. Validation des produits + calcul --------------
            subtotal_ht = ZERO
            tax_total = ZERO
            order_items_data = []

            for ci in cart_items:
                product = ci.product
                variant = ci.variant

                # 4a. Produit actif
                if not product.is_active:
                    raise ProductUnavailableError(
                        f"Le produit « {product.slug} » n'est plus disponible."
                    )

                # 4b. Canal de vente
                if source == "web" and not product.is_available_online:
                    raise ProductUnavailableError(
                        f"Le produit « {product.slug} » n'est pas vendable en ligne."
                    )
                if source == "pos" and not product.is_available_pos:
                    raise ProductUnavailableError(
                        f"Le produit « {product.slug} » n'est pas vendable en caisse."
                    )

                # 4c. Variante active
                if variant is not None and not variant.is_active:
                    raise ProductUnavailableError(
                        f"La variante « {variant.sku} » n'est plus disponible."
                    )

                # 4d. Prix courant (TTC)
                if variant is not None:
                    unit_price = variant.price
                else:
                    unit_price = product.base_price

                # 4e. Personnalisation
                customization_price = cls._compute_customization_price(ci)

                # 4f. Ligne TTC
                line_total_ttc = (ci.quantity * (unit_price + customization_price)).quantize(
                    THREE, rounding=ROUND_HALF_UP
                )

                # 4g. Taxe (TVA incluse dans le prix TTC)
                tax_rate = product.tax_rate
                line_tax = cls._extract_tax_from_ttc(line_total_ttc, tax_rate)
                line_total_ht = line_total_ttc - line_tax

                subtotal_ht += line_total_ht
                tax_total += line_tax

                order_items_data.append({
                    "product": product,
                    "variant": variant,
                    "product_name_snapshot": product.name,
                    "variant_name_snapshot": (variant.name if variant else {}),
                    "quantity": ci.quantity,
                    "unit_price": unit_price,
                    "customization_price": customization_price,
                    "tax_rate": tax_rate,
                    "line_total": line_total_ttc,
                    "customization_data": ci.customization_selections or [],
                    "custom_message": ci.custom_message or "",
                    "custom_image": ci.custom_image,
                })

            # --- 5. Coupon ------------------------------------------
            discount_total = ZERO
            if cart.coupon_id:
                try:
                    CouponService.validate(
                        cart.coupon,
                        customer=cart.customer,
                        subtotal=subtotal_ht,
                    )
                except CouponInvalidError:
                    raise  # remonter tel quel
                discount_total = CouponService.compute_discount(
                    cart.coupon, subtotal_ht
                )

            # --- 6. Frais de livraison ------------------------------
            delivery_fee = cls._compute_delivery_fee(
                cart=cart,
                order_type=order_type,
                subtotal_ht=subtotal_ht,
            )

            # --- 7. Timbre fiscal -----------------------------------
            fiscal_stamp = tenant.fiscal_stamp_amount

            # --- 8. Grand total -------------------------------------
            grand_total = (
                subtotal_ht - discount_total + delivery_fee + tax_total + fiscal_stamp
            ).quantize(THREE, rounding=ROUND_HALF_UP)

            # --- 9. Validation commande personnalisée ---------------
            if order_type == Order.OrderType.CUSTOM_CAKE and not scheduled_for:
                raise ValidationError(
                    "Une commande personnalisée doit avoir une date/heure souhaitée."
                )
            if scheduled_for and scheduled_for <= timezone.now():
                raise ValidationError(
                    "La date souhaitée doit être dans le futur."
                )

            # --- 10. Génération du numéro ---------------------------
            order_number = cls._generate_order_number(cart.tenant_id)

            # --- 11. Création de l'Order ----------------------------
            try:
                order = Order.objects.create(
                    tenant_id=cart.tenant_id,
                    branch_id=cart.branch_id,
                    order_number=order_number,
                    customer=cart.customer,
                    coupon=cart.coupon if cart.coupon_id else None,
                    source=source,
                    order_type=order_type,
                    status=Order.Status.PENDING,
                    payment_status=Order.PaymentStatus.UNPAID,
                    subtotal=subtotal_ht,
                    discount_total=discount_total,
                    delivery_fee=delivery_fee,
                    tax_total=tax_total,
                    fiscal_stamp_amount=fiscal_stamp,
                    grand_total=grand_total,
                    deposit_required=ZERO,
                    deposit_paid=ZERO,
                    scheduled_for=scheduled_for,
                    customer_notes=customer_notes,
                    internal_notes=internal_notes,
                    idempotency_key=idempotency_key,
                )
            except IntegrityError:
                # Race condition sur idempotency_key
                if idempotency_key:
                    return Order.unscoped_objects.get(
                        tenant_id=cart.tenant_id,
                        idempotency_key=idempotency_key,
                    )
                raise

            # --- 12. Création des OrderItems ------------------------
            for item_data in order_items_data:
                OrderItem.objects.create(
                    tenant_id=cart.tenant_id,
                    order=order,
                    **item_data,
                )

            # --- 13. Consommation du coupon -------------------------
            if cart.coupon_id and discount_total > ZERO:
                CouponService.redeem(
                    cart.coupon,
                    customer=cart.customer,
                    order=order,
                    discount_applied=discount_total,
                )

            # --- 14. Suppression du panier --------------------------
            cart.delete()

            logger.info(
                "Commande %s créée (tenant=%s, total=%s TND)",
                order.order_number, cart.tenant_id, grand_total,
            )
            return order

    # ------------------------------------------------------------------ #
    #  Transitions
    # ------------------------------------------------------------------ #
    @classmethod
    def transition_to(
        cls,
        order,
        new_status: str,
        *,
        changed_by=None,
        comment: str = "",
    ):
        """
        Fait transiter une commande vers un nouveau statut.

        - Vérifie la machine à états.
        - Met à jour `status` (update atomique).
        - Ajoute une entrée `OrderStatusHistory`.
        """
        from apps.orders.models import Order, OrderStatusHistory

        if not order.can_transition_to(new_status):
            raise InvalidTransitionError(
                f"Transition invalide : {order.status} → {new_status}."
            )

        old_status = order.status

        with transaction.atomic():
            # Verrou pour éviter les doubles transitions
            locked = Order.unscoped_objects.select_for_update().get(pk=order.pk)

            if locked.status != old_status:
                raise InvalidTransitionError(
                    "La commande a été modifiée entre-temps, réessayez."
                )

            Order.unscoped_objects.filter(pk=order.pk).update(status=new_status)

            OrderStatusHistory.objects.create(
                tenant_id=order.tenant_id,
                order=order,
                from_status=old_status,
                to_status=new_status,
                changed_by=changed_by,
                comment=comment,
            )

            order.status = new_status
            order.refresh_from_db()

        logger.info(
            "Commande %s : %s → %s (par %s)",
            order.order_number, old_status, new_status,
            changed_by.email if changed_by else "système",
        )
        return order

    @classmethod
    def cancel(cls, order, *, reason: str, changed_by=None):
        """Annule une commande (transition vers CANCELLED)."""
        if not reason or not reason.strip():
            raise ValidationError("Un motif d'annulation est obligatoire.")
        return cls.transition_to(
            order,
            "cancelled",
            changed_by=changed_by,
            comment=reason.strip(),
        )

    # ------------------------------------------------------------------ #
    #  Helpers internes
    # ------------------------------------------------------------------ #
    @staticmethod
    def _compute_customization_price(cart_item) -> Decimal:
        """
        Calcule le supplément de personnalisation (TTC).

        Format attendu de `customization_selections` :
            [{"option_id": "<uuid>"}, ...]
        ou simplement : ["<uuid>", ...]
        """
        from apps.customizations.models import CustomizationOption

        if not cart_item.customization_selections:
            return ZERO

        total = ZERO
        for sel in cart_item.customization_selections:
            option_id = sel.get("option_id") if isinstance(sel, dict) else sel
            if not option_id:
                continue
            try:
                option = CustomizationOption.objects.get(pk=option_id)
            except CustomizationOption.DoesNotExist:
                raise ValidationError(
                    f"Option de personnalisation introuvable : {option_id}"
                )
            if not option.is_active:
                raise ValidationError(
                    f"L'option « {option} » n'est plus disponible."
                )
            total += option.extra_price

        return total.quantize(THREE, rounding=ROUND_HALF_UP)

    @staticmethod
    def _extract_tax_from_ttc(ttc: Decimal, rate: Decimal) -> Decimal:
        """
        Extrait la TVA d'un montant TTC.

        Formule : tax = TTC × rate / (100 + rate)
        """
        if ttc == 0 or rate == 0:
            return ZERO
        return (ttc * rate / (Decimal("100") + rate)).quantize(
            THREE, rounding=ROUND_HALF_UP
        )

    @staticmethod
    def _compute_delivery_fee(*, cart, order_type, subtotal_ht: Decimal) -> Decimal:
        """Calcule les frais de livraison selon la zone (si DELIVERY)."""
        from apps.branches.models import DeliveryZone
        from apps.orders.models import Order

        if order_type != Order.OrderType.DELIVERY:
            return ZERO

        # Cherche une zone de livraison active pour cette branche
        # NOTE : simplifié pour v1 — le vrai matching géolocalisé viendra plus tard.
        zone = (
            DeliveryZone.objects
            .filter(branch_id=cart.branch_id, is_active=True)
            .order_by("delivery_fee")
            .first()
        )
        if zone is None:
            return ZERO

        if (
            zone.free_delivery_threshold is not None
            and subtotal_ht >= zone.free_delivery_threshold
        ):
            return ZERO

        return zone.delivery_fee

    @staticmethod
    def _generate_order_number(tenant_id) -> str:
        """Génère un numéro de commande unique par tenant."""
        today = timezone.localdate().strftime("%Y%m%d")
        suffix = uuid.uuid4().hex[:6].upper()
        return f"ORD-{today}-{suffix}"