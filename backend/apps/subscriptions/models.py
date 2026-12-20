"""Plans tarifaires SaaS et abonnements multi-tenant."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel


# États considérés comme « abonnement en cours » pour un tenant.
ACTIVE_LIKE_STATUSES = ("trialing", "active", "past_due")


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------
class Plan(BaseModel):
    """Plan tarifaire SaaS (Starter, Pro, Enterprise)."""

    code = models.SlugField(max_length=50, unique=True)
    name = models.JSONField(
        default=dict,
        help_text='{"fr": "...", "ar": "...", "en": "..."}',
    )
    description = models.JSONField(default=dict, blank=True)

    monthly_price = models.DecimalField(
        _("Prix mensuel (TND)"),
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    yearly_price = models.DecimalField(
        _("Prix annuel (TND)"),
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    trial_days = models.PositiveIntegerField(default=14)

    # Quotas par tenant
    max_branches = models.PositiveIntegerField(default=1)
    max_users = models.PositiveIntegerField(default=5)
    max_products = models.PositiveIntegerField(default=100)

    # Fonctionnalités activées (ex: {"pos": true, "mobile_app": true, "loyalty": true})
    features = models.JSONField(default=dict, blank=True)

    is_active = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "subscriptions_plan"
        verbose_name = _("Plan tarifaire")
        verbose_name_plural = _("Plans tarifaires")
        # FIX: `-created_at` en tie-breaker pour un ordre déterministe
        # (sinon deux plans avec même sort_order et même prix sont ordonnés
        # arbitrairement par la DB).
        ordering = ["sort_order", "monthly_price", "-created_at"]

    def __str__(self) -> str:
        return f"{self.code} ({self.monthly_price} TND/mois)"

    # -----------------------------------------------------------------------
    # Validation
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: au moins une langue dans `name` (sinon plan non affichable).
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom du plan doit contenir au moins une langue.")}
            )

        # FIX: cohérence des quotas (au moins 1 utilisateur, 1 branche, etc.).
        for field_name in ("max_branches", "max_users", "max_products"):
            value = getattr(self, field_name)
            if value is not None and value < 1:
                raise ValidationError(
                    {field_name: _("Le quota doit être au moins 1.")}
                )

        # FIX: cohérence basique des prix (le prix annuel n'est pas
        # nécessairement 12x le mensuel à cause des remises, mais un prix
        # annuel nul alors que le mensuel est > 0 est probablement une erreur).
        if (
            self.monthly_price is not None
            and self.yearly_price is not None
            and self.monthly_price > 0
            and self.yearly_price == 0
        ):
            raise ValidationError(
                {
                    "yearly_price": _(
                        "Le prix annuel ne peut pas être nul si le prix "
                        "mensuel est positif."
                    )
                }
            )

        # FIX: `features` doit être un dict de booléens.
        if not isinstance(self.features, dict):
            raise ValidationError(
                {"features": _("Les fonctionnalités doivent être un objet JSON.")}
            )
        for key, value in self.features.items():
            if not isinstance(value, bool):
                raise ValidationError(
                    {
                        "features": _(
                            "La fonctionnalité '%(key)s' doit être booléenne."
                        )
                        % {"key": key}
                    }
                )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du code (slug).
        if self.code:
            self.code = self.code.lower().strip()

        # FIX: exécute clean() + validateurs de champ.
        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# Subscription
# ---------------------------------------------------------------------------
class Subscription(BaseModel):
    """Abonnement d'un Tenant à un Plan tarifaire."""

    class BillingCycle(models.TextChoices):
        MONTHLY = "monthly", _("Mensuel")
        YEARLY = "yearly", _("Annuel")

    class Status(models.TextChoices):
        TRIALING = "trialing", _("En essai")
        ACTIVE = "active", _("Actif")
        PAST_DUE = "past_due", _("Paiement en retard")
        SUSPENDED = "suspended", _("Suspendu")
        CANCELLED = "cancelled", _("Annulé")
        EXPIRED = "expired", _("Expiré")

    tenant = models.ForeignKey(
        "tenants.Tenant",
        on_delete=models.PROTECT,
        related_name="subscriptions",
    )
    plan = models.ForeignKey(
        Plan,
        on_delete=models.PROTECT,
        related_name="subscriptions",
    )
    billing_cycle = models.CharField(
        max_length=20,
        choices=BillingCycle.choices,
        default=BillingCycle.MONTHLY,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.TRIALING,
        db_index=True,
    )
    price_at_subscription = models.DecimalField(
        _("Montant snapshot (TND)"),
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(db_index=True)
    auto_renew = models.BooleanField(default=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, max_length=2000)

    class Meta:
        db_table = "subscriptions_subscription"
        verbose_name = _("Abonnement")
        verbose_name_plural = _("Abonnements")
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "status"]),
            models.Index(fields=["ends_at", "status"]),
        ]
        constraints = [
            # FIX: un seul abonnement « en cours » par tenant à un instant t.
            # Évite la double facturation / le conflit de quotas.
            models.UniqueConstraint(
                fields=["tenant"],
                condition=Q(status__in=ACTIVE_LIKE_STATUSES),
                name="unique_active_subscription_per_tenant",
            ),
            # FIX: cohérence temporelle garantie côté DB.
            models.CheckConstraint(
                check=Q(ends_at__gt=models.F("starts_at")),
                name="subscription_ends_after_starts",
            ),
            # FIX: `cancelled_at` requis ssi status=CANCELLED (si non-NULL,
            # doit être renseigné). Note: PostgreSQL supporte
            # `(status='cancelled') = (cancelled_at IS NOT NULL)` via un
            # CheckConstraint Q(...) | Q(...).
            models.CheckConstraint(
                check=(
                    Q(status="cancelled", cancelled_at__isnull=False)
                    | ~Q(status="cancelled")
                ),
                name="subscription_cancelled_at_required",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.tenant.slug} -> {self.plan.code} [{self.status}]"

    # -----------------------------------------------------------------------
    # Validation
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence temporelle -------------------------------------
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError(
                {"ends_at": _("La date de fin doit être postérieure à la date de début.")}
            )

        # --- 2. Cohérence status ↔ cancelled_at --------------------------
        if self.status == self.Status.CANCELLED and not self.cancelled_at:
            raise ValidationError(
                {
                    "cancelled_at": _(
                        "Un abonnement annulé doit avoir une date d'annulation."
                    )
                }
            )
        if self.status != self.Status.CANCELLED and self.cancelled_at:
            raise ValidationError(
                {
                    "cancelled_at": _(
                        "La date d'annulation ne doit être renseignée que "
                        "pour un abonnement annulé."
                    )
                }
            )

        # --- 3. Cohérence price_at_subscription ↔ plan -------------------
        # FIX: avertit si le snapshot ne correspond à aucun tarif du plan
        # (négociation possible → on tolère, mais on documente via
        # un `price_is_custom` — optionnel — ou on loggue. Ici, on bloque
        # les incohérences évidentes : prix < 0 déjà couvert par le
        # validateur ; on vérifie le cas plan gratuit.
        if self.plan_id and self.price_at_subscription is not None:
            if (
                self.plan.monthly_price == 0
                and self.plan.yearly_price == 0
                and self.price_at_subscription > 0
            ):
                raise ValidationError(
                    {
                        "price_at_subscription": _(
                            "Un plan gratuit ne peut pas avoir un prix "
                            "d'abonnement positif."
                        )
                    }
                )

        # --- 4. Plan actif -----------------------------------------------
        if self.plan_id and not self.plan.is_active:
            raise ValidationError(
                {"plan": _("Impossible de souscrire à un plan inactif.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: exécute clean() + validateurs avant toute écriture.
        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    @property
    def is_current(self) -> bool:
        """True si l'abonnement est dans sa période de validité."""
        now = timezone.now()
        return (
            self.status in ACTIVE_LIKE_STATUSES
            and self.starts_at <= now < self.ends_at
        )