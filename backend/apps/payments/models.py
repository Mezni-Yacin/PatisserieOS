"""Paiements : Payment, transactions financières multi-sources."""

from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


# FIX: validation ISO 4217 (3 lettres majuscules).
CURRENCY_VALIDATOR = RegexValidator(
    regex=r"^[A-Z]{3}$",
    message=_("Code devise ISO 4217 attendu (3 lettres majuscules, ex: TND)."),
)


# FIX: transitions de statut autorisées pour un paiement.
ALLOWED_PAYMENT_TRANSITIONS = {
    "pending": {"authorized", "paid", "failed", "cancelled"},
    "authorized": {"paid", "failed", "cancelled"},
    "paid": {"refunded"},
    "failed": {"pending"},        # retry possible
    "refunded": set(),            # état terminal
    "cancelled": set(),           # état terminal
}


class Payment(TenantAwareModel):
    """Transaction financière (Commande en ligne, COD, Caisse POS ou Abonnement SaaS)."""

    class Method(models.TextChoices):
        CASH = "cash", _("Espèces")
        COD = "cod", _("Paiement à la livraison (COD)")
        CARD_TPE = "card_tpe", _("Carte bancaire (TPE)")
        ONLINE_GATEWAY = "online_gateway", _("Paiement en ligne")
        BANK_TRANSFER = "bank_transfer", _("Virement / Chèque")
        LOYALTY_WALLET = "loyalty_wallet", _("Points fidélité")

    class Status(models.TextChoices):
        PENDING = "pending", _("En attente")
        AUTHORIZED = "authorized", _("Autorisé")
        PAID = "paid", _("Payé")
        FAILED = "failed", _("Échoué")
        REFUNDED = "refunded", _("Remboursé")
        CANCELLED = "cancelled", _("Annulé")

    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payments",
    )
    pos_sale = models.ForeignKey(
        "pos.POSSale",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payments",
    )
    subscription = models.ForeignKey(
        "subscriptions.Subscription",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="payments",
    )

    payment_method = models.CharField(max_length=30, choices=Method.choices)
    provider = models.CharField(
        max_length=50,
        blank=True,
        help_text="Ex: manual, cod, konnect, flouci, clictopay",
    )
    provider_reference = models.CharField(max_length=150, blank=True, db_index=True)

    amount = models.DecimalField(
        _("Montant (TND)"),
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    # FIX: validation ISO 4217.
    currency = models.CharField(
        max_length=3,
        default="TND",
        validators=[CURRENCY_VALIDATOR],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    # FIX: idempotence scopée par tenant (cohérent avec Order).
    idempotency_key = models.CharField(
        max_length=100,
        null=True,
        blank=True,
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    raw_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "payments_payment"
        verbose_name = _("Paiement")
        verbose_name_plural = _("Paiements")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            # FIX: exactement une FK source (order XOR pos_sale XOR subscription).
            models.CheckConstraint(
                check=(
                    (
                        Q(order__isnull=False).__and__(
                            Q(pos_sale__isnull=True)
                        ).__and__(Q(subscription__isnull=True))
                    )
                    | (
                        Q(order__isnull=True).__and__(
                            Q(pos_sale__isnull=False)
                        ).__and__(Q(subscription__isnull=True))
                    )
                    | (
                        Q(order__isnull=True).__and__(
                            Q(pos_sale__isnull=True)
                        ).__and__(Q(subscription__isnull=False))
                    )
                ),
                name="payment_exactly_one_source",
            ),
            # FIX: idempotence scopée par tenant.
            models.UniqueConstraint(
                fields=["tenant", "idempotency_key"],
                condition=Q(idempotency_key__isnull=False),
                name="unique_payment_idemp_per_tenant",
            ),
            # FIX: référence provider unique par (tenant, provider).
            models.UniqueConstraint(
                fields=["tenant", "provider", "provider_reference"],
                condition=~Q(provider_reference=""),
                name="unique_provider_reference_per_tenant",
            ),
            # FIX: un paiement PAID doit avoir paid_at.
            models.CheckConstraint(
                check=(
                    Q(status="paid", paid_at__isnull=False)
                    | ~Q(status="paid")
                ),
                name="payment_paid_has_paid_at",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "status", "created_at"]),
            # FIX: requêtes fréquentes par source.
            models.Index(fields=["tenant", "order"]),
            models.Index(fields=["tenant", "pos_sale"]),
            models.Index(fields=["tenant", "subscription"]),
        ]

    def __str__(self) -> str:
        return f"{self.payment_method} - {self.amount} TND [{self.status}]"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def _get_source(self):
        """Retourne la ressource source du paiement (order/pos_sale/subscription)."""
        if self.order_id:
            return self.order, "order"
        if self.pos_sale_id:
            return self.pos_sale, "pos_sale"
        if self.subscription_id:
            return self.subscription, "subscription"
        return None, None

    def clean(self):
        super().clean()

        # --- 1. Exactement une source -----------------------------------
        sources = sum(
            bool(x)
            for x in (self.order_id, self.pos_sale_id, self.subscription_id)
        )
        if sources == 0:
            raise ValidationError(
                _(
                    "Un paiement doit être rattaché à exactement une source "
                    "(commande, vente POS ou abonnement)."
                )
            )
        if sources > 1:
            raise ValidationError(
                _(
                    "Un paiement ne peut être rattaché qu'à une seule source "
                    "(commande, vente POS ou abonnement)."
                )
            )

        # --- 2. Cohérence source ↔ tenant -------------------------------
        source_obj, source_name = self._get_source()
        if source_obj is not None and self.tenant_id:
            try:
                source_tenant_id = source_obj.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {source_name: _("La ressource source n'existe pas.")}
                )
            if source_tenant_id != self.tenant_id:
                raise ValidationError(
                    {
                        source_name: _(
                            "La ressource source appartient à un autre tenant."
                        )
                    }
                )

        # --- 3. Cohérence comptable avec la commande --------------------
        # FIX: la somme des paiements PAID d'une commande ne doit pas
        # dépasser le grand_total.
        if (
            self.order_id
            and self.amount is not None
            and self.status == self.Status.PAID
        ):
            try:
                order_total = self.order.grand_total
            except ObjectDoesNotExist:
                order_total = None
            if order_total is not None:
                already_paid = (
                    type(self).objects.filter(
                        order_id=self.order_id,
                        status=self.Status.PAID,
                    )
                    .exclude(pk=self.pk)
                    .aggregate(total=models.Sum("amount"))["total"]
                    or Decimal("0.000")
                )
                if already_paid + self.amount > order_total:
                    raise ValidationError(
                        {
                            "amount": _(
                                "Le cumul des paiements (déjà %(already)s + "
                                "nouveau %(new)s) dépasse le total de la "
                                "commande (%(total)s TND)."
                            )
                            % {
                                "already": already_paid,
                                "new": self.amount,
                                "total": order_total,
                            }
                        }
                    )

        # --- 4. Cohérence status ↔ paid_at ------------------------------
        if self.status == self.Status.PAID and not self.paid_at:
            raise ValidationError(
                {"paid_at": _("Un paiement payé doit avoir une date de paiement.")}
            )
        if self.status != self.Status.PAID and self.paid_at:
            raise ValidationError(
                {
                    "paid_at": _(
                        "La date de paiement ne doit être renseignée que "
                        "pour un paiement au statut 'payé'."
                    )
                }
            )

        # --- 5. Montant positif pour PAID -------------------------------
        if self.status == self.Status.PAID and self.amount == 0:
            raise ValidationError(
                {"amount": _("Un paiement payé ne peut pas avoir un montant nul.")}
            )

        # --- 6. Devise cohérente avec le tenant -------------------------
        # FIX: un paiement doit utiliser la devise par défaut du tenant
        # (sauf si multi-devise activé explicitement).
        if self.tenant_id:
            try:
                tenant_currency = self.tenant.default_currency
            except ObjectDoesNotExist:
                tenant_currency = None
            if tenant_currency and self.currency != tenant_currency:
                raise ValidationError(
                    {
                        "currency": _(
                            "La devise du paiement (%(payment)s) ne correspond "
                            "pas à la devise du tenant (%(tenant)s)."
                        )
                        % {"payment": self.currency, "tenant": tenant_currency}
                    }
                )

        # --- 7. raw_metadata : dict -------------------------------------
        if self.raw_metadata is not None and not isinstance(self.raw_metadata, dict):
            raise ValidationError(
                {"raw_metadata": _("Les métadonnées doivent être un objet JSON.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation provider / currency.
        if self.provider:
            self.provider = self.provider.lower().strip()
        if self.currency:
            self.currency = self.currency.upper().strip()
        if self.provider_reference:
            self.provider_reference = self.provider_reference.strip()

        # FIX: assigner tenant_id depuis le contexte/source AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None:
            source_obj, _ = self._get_source()
            if source_obj is not None:
                self.tenant_id = source_obj.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Machine à états
    # -----------------------------------------------------------------------
    def can_transition_to(self, new_status: str) -> bool:
        """FIX: vérifie qu'une transition de statut est autorisée."""
        return new_status in ALLOWED_PAYMENT_TRANSITIONS.get(self.status, set())

    def transition_to(self, new_status: str, *, paid_at=None) -> None:
        """
        FIX: transition atomique avec gestion automatique de `paid_at`.

        À appeler depuis un service de paiement, jamais directement en vue.
        """
        if not self.can_transition_to(new_status):
            raise ValidationError(
                _("Transition de paiement invalide : %(current)s → %(new)s.")
                % {"current": self.status, "new": new_status}
            )

        self.status = new_status
        if new_status == self.Status.PAID and not self.paid_at:
            self.paid_at = paid_at or timezone.now()

        self.full_clean()
        self.save()