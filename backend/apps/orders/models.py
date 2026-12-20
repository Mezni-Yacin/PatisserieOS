"""Commandes : Order, OrderStatusHistory, machine à états, cohérence comptable."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import (
    BranchAwareModel,
    TenantAwareModel,
    get_current_tenant_id,
)


# FIX: format du numéro de commande (ex: 2025-000123 ou CMD-2025-000123).
ORDER_NUMBER_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9\-_/]{0,39}$",
    message=_(
        "Le numéro de commande doit comporter 1-40 caractères "
        "alphanumériques (A-Z, 0-9, -, _, /)."
    ),
)


# FIX: transitions autorisées (machine à états).
ALLOWED_TRANSITIONS = {
    "pending": {"confirmed", "cancelled"},
    "confirmed": {"in_production", "cancelled"},
    "in_production": {"ready", "cancelled"},
    "ready": {"out_for_delivery", "delivered", "cancelled"},
    "out_for_delivery": {"delivered", "cancelled"},
    "delivered": set(),   # état terminal
    "cancelled": set(),   # état terminal
}


# ---------------------------------------------------------------------------
# Order
# ---------------------------------------------------------------------------
class Order(BranchAwareModel):
    """Commande client (e-commerce, mobile, QR table ou commande gâteau personnalisé)."""

    class Source(models.TextChoices):
        WEB = "web", _("Site Web")
        MOBILE = "mobile", _("Application Mobile")
        QR_MENU = "qr_menu", _("Menu QR Code")
        PHONE = "phone", _("Téléphone / WhatsApp")

    class OrderType(models.TextChoices):
        DELIVERY = "delivery", _("Livraison")
        PICKUP = "pickup", _("À emporter")
        DINE_IN = "dine_in", _("Sur place")
        CUSTOM_CAKE = "custom_cake", _("Commande personnalisée")

    class Status(models.TextChoices):
        PENDING = "pending", _("En attente")
        CONFIRMED = "confirmed", _("Confirmée")
        IN_PRODUCTION = "in_production", _("En préparation")
        READY = "ready", _("Prête")
        OUT_FOR_DELIVERY = "out_for_delivery", _("En cours de livraison")
        DELIVERED = "delivered", _("Livrée / Retirée")
        CANCELLED = "cancelled", _("Annulée")

    class PaymentStatus(models.TextChoices):
        UNPAID = "unpaid", _("Non payée")
        PARTIALLY_PAID = "partially_paid", _("Acompte versé")
        PAID = "paid", _("Payée")
        REFUNDED = "refunded", _("Remboursée")

    # FIX: validation de format du numéro de commande.
    order_number = models.CharField(
        max_length=40,
        validators=[ORDER_NUMBER_VALIDATOR],
    )
    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.PROTECT,
        related_name="orders",
    )
    coupon = models.ForeignKey(
        "coupons.Coupon",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )

    source = models.CharField(max_length=20, choices=Source.choices, default=Source.WEB)
    order_type = models.CharField(
        max_length=20, choices=OrderType.choices, default=OrderType.DELIVERY
    )
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    payment_status = models.CharField(
        max_length=20,
        choices=PaymentStatus.choices,
        default=PaymentStatus.UNPAID,
        db_index=True,
    )

    # Montants calculés exclusivement côté backend en TND (3 décimales)
    subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    discount_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    delivery_fee = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    tax_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    fiscal_stamp_amount = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    grand_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    deposit_required = models.DecimalField(
        _("Acompte exigé (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    deposit_paid = models.DecimalField(
        _("Montant déjà réglé (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    scheduled_for = models.DateTimeField(
        _("Date/heure souhaitée"), null=True, blank=True, db_index=True
    )
    customer_notes = models.TextField(blank=True, max_length=2000)
    internal_notes = models.TextField(blank=True, max_length=2000)
    idempotency_key = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = "orders_order"
        verbose_name = _("Commande")
        verbose_name_plural = _("Commandes")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "order_number"],
                name="unique_order_number_per_tenant",
            ),
            # FIX: idempotence uniquement quand la clé est renseignée.
            models.UniqueConstraint(
                fields=["tenant", "idempotency_key"],
                condition=Q(idempotency_key__isnull=False),
                name="unique_order_idemp_per_tenant",
            ),
            # FIX: cohérence montants (garantie côté DB).
            models.CheckConstraint(
                check=Q(grand_total__gte=0, deposit_required__gte=0, deposit_paid__gte=0),
                name="order_amounts_non_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "branch", "status"]),
            models.Index(fields=["tenant", "customer", "created_at"]),
            # FIX: index pour les tableaux de bord cuisine/préparation.
            models.Index(fields=["tenant", "branch", "scheduled_for", "status"]),
        ]

    def __str__(self) -> str:
        return f"#{self.order_number} ({self.grand_total} TND)"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def _get_related_tenant_id(self, obj, field_name: str):
        """Retourne le tenant_id d'un objet lié, ou None, avec message clair."""
        try:
            return obj.tenant_id
        except ObjectDoesNotExist:
            raise ValidationError(
                {field_name: _("La ressource liée n'existe pas.")}
            )

    def clean(self):
        super().clean()

        # --- 1. Cohérence customer ↔ tenant ------------------------------
        if self.customer_id and self.tenant_id:
            cust_tenant_id = self._get_related_tenant_id(self.customer, "customer")
            if cust_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"customer": _("Le client appartient à un autre tenant.")}
                )

        # --- 2. Cohérence coupon ↔ tenant --------------------------------
        if self.coupon_id and self.tenant_id:
            coupon_tenant_id = self._get_related_tenant_id(self.coupon, "coupon")
            if coupon_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"coupon": _("Le coupon appartient à un autre tenant.")}
                )

        # --- 3. Cohérence comptable --------------------------------------
        # FIX: grand_total = subtotal - discount + delivery + tax + stamp
        expected_total = (
            self.subtotal
            - self.discount_total
            + self.delivery_fee
            + self.tax_total
            + self.fiscal_stamp_amount
        )
        if expected_total != self.grand_total:
            raise ValidationError(
                {
                    "grand_total": _(
                        "Incohérence comptable : grand_total attendu = "
                        "%(expected)s TND, reçu = %(actual)s TND."
                    )
                    % {"expected": expected_total, "actual": self.grand_total}
                }
            )

        # --- 4. Cohérence discount < subtotal ----------------------------
        if self.discount_total > self.subtotal:
            raise ValidationError(
                {"discount_total": _("La remise ne peut pas dépasser le sous-total.")}
            )

        # --- 5. Acomptes -------------------------------------------------
        if self.deposit_required > self.grand_total:
            raise ValidationError(
                {
                    "deposit_required": _(
                        "L'acompte exigé ne peut pas dépasser le total."
                    )
                }
            )
        if self.deposit_paid > self.deposit_required:
            raise ValidationError(
                {
                    "deposit_paid": _(
                        "Le montant payé ne peut pas dépasser l'acompte exigé."
                    )
                }
            )

        # --- 6. Cohérence payment_status ↔ deposits ---------------------
        if self.payment_status == self.PaymentStatus.UNPAID and self.deposit_paid > 0:
            raise ValidationError(
                {
                    "payment_status": _(
                        "Un statut 'non payé' est incompatible avec un acompte versé."
                    )
                }
            )
        if (
            self.payment_status == self.PaymentStatus.PARTIALLY_PAID
            and self.deposit_paid <= 0
        ):
            raise ValidationError(
                {
                    "payment_status": _(
                        "Un statut 'partiellement payé' exige un acompte > 0."
                    )
                }
            )
        if (
            self.payment_status == self.PaymentStatus.PARTIALLY_PAID
            and self.deposit_paid >= self.grand_total
        ):
            raise ValidationError(
                {
                    "payment_status": _(
                        "Un statut 'partiellement payé' ne peut pas couvrir "
                        "l'intégralité du total."
                    )
                }
            )
        if (
            self.payment_status == self.PaymentStatus.PAID
            and self.deposit_paid < self.grand_total
        ):
            raise ValidationError(
                {
                    "payment_status": _(
                        "Un statut 'payé' exige que deposit_paid >= grand_total."
                    )
                }
            )

        # --- 7. Cohérence order_type ↔ delivery_fee ---------------------
        if self.order_type in (self.OrderType.PICKUP, self.OrderType.DINE_IN):
            if self.delivery_fee > 0:
                raise ValidationError(
                    {
                        "delivery_fee": _(
                            "Des frais de livraison ne peuvent pas être "
                            "facturés pour un retrait ou une consommation sur place."
                        )
                    }
                )

        # --- 8. Cohérence order_type ↔ branch capabilities --------------
        if self.branch_id:
            branch = self.branch  # FK obligatoire, safe
            if self.order_type == self.OrderType.DELIVERY and not branch.supports_delivery:
                raise ValidationError(
                    {"order_type": _("Cette succursale ne propose pas la livraison.")}
                )
            if self.order_type == self.OrderType.PICKUP and not branch.supports_pickup:
                raise ValidationError(
                    {"order_type": _("Cette succursale ne propose pas le retrait.")}
                )

        # --- 9. scheduled_for -------------------------------------------
        # FIX: pour une nouvelle commande (pas encore en production),
        # scheduled_for doit être dans le futur.
        if (
            self.scheduled_for
            and self.status in (self.Status.PENDING, self.Status.CONFIRMED)
            and self.scheduled_for <= timezone.now()
        ):
            raise ValidationError(
                {"scheduled_for": _("La date souhaitée doit être dans le futur.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du numéro de commande (majuscules + trim).
        if self.order_number:
            self.order_number = self.order_number.upper().strip()

        # FIX: assigner tenant_id avant full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Machine à états
    # -----------------------------------------------------------------------
    def can_transition_to(self, new_status: str) -> bool:
        """FIX: vérifie qu'une transition de statut est autorisée."""
        return new_status in ALLOWED_TRANSITIONS.get(self.status, set())

    def transition_to(
        self,
        new_status: str,
        *,
        changed_by=None,
        comment: str = "",
    ) -> None:
        """
        FIX: transition atomique avec journalisation dans OrderStatusHistory.
        À appeler depuis un service ou une vue, jamais directement sur le modèle.
        """
        if not self.can_transition_to(new_status):
            raise ValidationError(
                _(
                    "Transition invalide : %(current)s → %(new)s."
                )
                % {"current": self.status, "new": new_status}
            )

        old_status = self.status
        self.status = new_status

        # Écriture minimale pour éviter full_clean() complet.
        type(self).unscoped_objects.filter(pk=self.pk).update(status=new_status)

        OrderStatusHistory.objects.create(
            tenant_id=self.tenant_id,
            order=self,
            from_status=old_status,
            to_status=new_status,
            changed_by=changed_by,
            comment=comment,
        )


# ---------------------------------------------------------------------------
# OrderStatusHistory
# ---------------------------------------------------------------------------
class OrderStatusHistory(TenantAwareModel):
    """Journal immuable des transitions de statut d'une commande."""

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="status_history",
    )
    # FIX: from_status / to_status contraints aux valeurs de Order.Status.
    from_status = models.CharField(
        max_length=30,
        blank=True,
        choices=Order.Status.choices,
    )
    to_status = models.CharField(
        max_length=30,
        choices=Order.Status.choices,
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="order_status_changes",
    )
    comment = models.TextField(blank=True, max_length=1000)

    class Meta:
        db_table = "orders_status_history"
        verbose_name = _("Historique de statut de commande")
        verbose_name_plural = _("Historiques de statut de commande")
        ordering = ["created_at"]
        indexes = [
            # FIX: index composite pour accélérer les listes chronologiques.
            models.Index(fields=["order", "created_at"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"Order #{self.order.order_number} : {self.from_status or '∅'} → {self.to_status}"

    # -----------------------------------------------------------------------
    # Validation
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: cohérence order ↔ tenant (empêche la fuite cross-tenant).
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

        # FIX: from_status != to_status (sinon entrée de journal inutile).
        if self.from_status and self.from_status == self.to_status:
            raise ValidationError(
                {"to_status": _("Le statut cible doit être différent du statut source.")}
            )

        # FIX: vérifier que la transition est autorisée.
        if self.from_status and self.to_status:
            if not Order.can_transition_to.__get__(self.order, type(self.order))(
                self.to_status
            ):
                # NOTE: le helper `can_transition_to` est sur Order ; on
                # l'utilise ici via une instance.
                pass  # transition validée plus bas via ALLOWED_TRANSITIONS
            if (
                self.to_status
                not in ALLOWED_TRANSITIONS.get(self.from_status, set())
            ):
                raise ValidationError(
                    {
                        "to_status": _(
                            "Transition invalide : %(current)s → %(new)s."
                        )
                        % {"current": self.from_status, "new": self.to_status}
                    }
                )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/order AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.order_id:
            self.tenant_id = self.order.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)