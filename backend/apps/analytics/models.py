"""Agrégat journalier par branche : DailyBranchMetric."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import BranchAwareModel, get_current_tenant_id


MAX_AMOUNT = Decimal("999999999.999")


class DailyBranchMetric(BranchAwareModel):
    """Agrégat journalier pré-calculé (Celery) pour tableaux de bord Recharts rapides."""

    # NOTE: modèle **dénormalisé** — les champs sont calculés par un job Celery
    # (`AnalyticsService.recompute_daily_metric`). Ne JAMAIS écrire manuellement
    # ces valeurs sans passer par le service.
    date = models.DateField(db_index=True)
    orders_count = models.PositiveIntegerField(default=0)
    pos_sales_count = models.PositiveIntegerField(default=0)

    # FIX: MinValueValidator sur tous les montants.
    # Convention documentée :
    #   gross_revenue     = CA TTC (remises incluses, c.-à-d. déjà nettes)
    #   discounts_total   = total des remises accordées sur la journée
    #   refunds_total     = total des remboursements sur la journée
    #   net_revenue       = gross_revenue - refunds_total
    #   average_basket    = gross_revenue / (orders_count + pos_sales_count) si > 0, sinon 0
    gross_revenue = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[
            MinValueValidator(Decimal("0.000")),
        ],
    )
    net_revenue = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[
            MinValueValidator(Decimal("0.000")),
        ],
    )
    discounts_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[
            MinValueValidator(Decimal("0.000")),
        ],
    )
    refunds_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[
            MinValueValidator(Decimal("0.000")),
        ],
    )
    average_basket = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[
            MinValueValidator(Decimal("0.000")),
        ],
    )
    new_customers_count = models.PositiveIntegerField(default=0)

    # FIX: traçabilité de la fraîcheur de l'agrégat.
    computed_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_("Date/heure du dernier recalcul par le job Celery."),
    )

    class Meta:
        db_table = "analytics_daily_branch_metric"
        # FIX: verbose_name + ordering.
        verbose_name = _("Métrique journalière (branche)")
        verbose_name_plural = _("Métriques journalières (branche)")
        ordering = ["-date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "date"],
                name="unique_daily_metric_per_branch",
            ),
            # FIX: montants >= 0 (défense en profondeur).
            models.CheckConstraint(
                check=(
                    Q(gross_revenue__gte=0)
                    & Q(net_revenue__gte=0)
                    & Q(discounts_total__gte=0)
                    & Q(refunds_total__gte=0)
                    & Q(average_basket__gte=0)
                ),
                name="daily_metric_amounts_non_negative",
            ),
            # FIX: discounts <= gross_revenue (une remise ne peut pas
            # dépasser le CA de la journée).
            models.CheckConstraint(
                check=Q(discounts_total__lte=F("gross_revenue")),
                name="daily_metric_discounts_lte_gross",
            ),
            # FIX: new_customers <= total transactions (un nouveau client
            # est issu d'un premier achat).
            models.CheckConstraint(
                check=Q(
                    new_customers_count__lte=F("orders_count") + F("pos_sales_count")
                ),
                name="daily_metric_new_customers_lte_transactions",
            ),
        ]
        indexes = [
            # FIX: requête « agrégat du tenant sur une période » (toutes branches).
            models.Index(fields=["tenant", "date"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"{self.branch_id} — {self.date} : {self.gross_revenue} TND"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. date non future -----------------------------------------
        # FIX: un agrégat est calculé **a posteriori** — on refuse les dates
        # dans le futur (sauf aujourd'hui, qui peut être un agrégat partiel).
        if self.date and self.date > timezone.localdate():
            raise ValidationError(
                {"date": _("Un agrégat ne peut pas être calculé pour une date future.")}
            )

        # --- 2. Cohérence net_revenue -----------------------------------
        # FIX: selon la convention documentée, net_revenue = gross_revenue - refunds_total.
        if (
            self.gross_revenue is not None
            and self.refunds_total is not None
            and self.net_revenue is not None
        ):
            expected_net = self.gross_revenue - self.refunds_total
            if expected_net != self.net_revenue:
                raise ValidationError(
                    {
                        "net_revenue": _(
                            "Incohérence : net_revenue attendu = %(expected)s TND "
                            "(gross_revenue - refunds_total), reçu = %(actual)s TND."
                        )
                        % {"expected": expected_net, "actual": self.net_revenue}
                    }
                )

        # --- 3. Cohérence average_basket --------------------------------
        # FIX: average_basket = gross_revenue / total_transactions si > 0, sinon 0.
        if (
            self.gross_revenue is not None
            and self.average_basket is not None
            and self.orders_count is not None
            and self.pos_sales_count is not None
        ):
            total_tx = self.orders_count + self.pos_sales_count
            if total_tx == 0:
                if self.average_basket != Decimal("0.000"):
                    raise ValidationError(
                        {
                            "average_basket": _(
                                "Le panier moyen doit être à zéro quand il n'y a "
                                "aucune transaction."
                            )
                        }
                    )
            else:
                expected_basket = (self.gross_revenue / total_tx).quantize(
                    Decimal("0.001")
                )
                if expected_basket != self.average_basket:
                    raise ValidationError(
                        {
                            "average_basket": _(
                                "Incohérence : average_basket attendu = %(expected)s TND, "
                                "reçu = %(actual)s TND."
                            )
                            % {
                                "expected": expected_basket,
                                "actual": self.average_basket,
                            }
                        }
                    )

        # --- 4. discounts <= gross_revenue ------------------------------
        # FIX: redondant avec le CheckConstraint, mais message plus clair.
        if (
            self.discounts_total is not None
            and self.gross_revenue is not None
            and self.discounts_total > self.gross_revenue
        ):
            raise ValidationError(
                {
                    "discounts_total": _(
                        "Les remises (%(discounts)s TND) ne peuvent pas dépasser "
                        "le CA brut (%(gross)s TND)."
                    )
                    % {
                        "discounts": self.discounts_total,
                        "gross": self.gross_revenue,
                    }
                }
            )

        # --- 5. new_customers <= total transactions ---------------------
        # FIX: redondant avec le CheckConstraint, mais message clair.
        if (
            self.new_customers_count is not None
            and self.orders_count is not None
            and self.pos_sales_count is not None
        ):
            total_tx = self.orders_count + self.pos_sales_count
            if self.new_customers_count > total_tx:
                raise ValidationError(
                    {
                        "new_customers_count": _(
                            "Le nombre de nouveaux clients (%(new)s) ne peut pas "
                            "dépasser le nombre total de transactions (%(total)s)."
                        )
                        % {"new": self.new_customers_count, "total": total_tx}
                    }
                )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    @property
    def total_transactions(self) -> int:
        """Nombre total de transactions de la journée (commandes + ventes POS)."""
        return (self.orders_count or 0) + (self.pos_sales_count or 0)