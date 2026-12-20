"""ViewSets DailyBranchMetric."""

from decimal import Decimal

from django.db.models import Sum
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import DailyBranchMetric
from .serializers import DailyBranchMetricSerializer


class DailyBranchMetricViewSet(viewsets.ReadOnlyModelViewSet):
    """
    /api/v1/analytics/daily-branch-metrics/

    Lecture seule — la donnée est calculée par Celery
    (`AnalyticsService.recompute_daily_metric`).

    Filtres :
      - `?branch=<uuid>` : restreint à une branche
      - `?date=YYYY-MM-DD` : date exacte
      - `?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD` : plage (inclusive)

    Actions :
      - `list` / `retrieve` : consultation
      - `summary` : agrégat sur la période/branche filtrée (CA total,
        panier moyen recalculé, nb de transactions, etc.)
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("branch", "date")
    ordering_fields = ("date", "gross_revenue", "orders_count")
    ordering = ("-date",)

    @property
    def required_permission(self):
        mapping = {
            "list": "analytics.view",
            "retrieve": "analytics.view",
            "summary": "analytics.view",
        }
        return mapping.get(self.action, "analytics.view")

    def get_serializer_class(self):
        return DailyBranchMetricSerializer

    def get_queryset(self):
        """
        Filtre par tenant (implicite via TenantAwareModel + middleware),
        puis par plage `date_from` / `date_to` si fournie dans la query.
        """
        qs = DailyBranchMetric.objects.select_related("branch").all()

        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")
        if date_from:
            qs = qs.filter(date__gte=date_from)
        if date_to:
            qs = qs.filter(date__lte=date_to)

        return qs

    # ------------------------------------------------------------------ #
    # Action : agrégat sur la période / branche filtrée
    # ------------------------------------------------------------------ #
    @action(detail=False, methods=["get"])
    def summary(self, request):
        """
        GET /api/v1/analytics/daily-branch-metrics/summary/

        Query params : mêmes que la liste (`branch`, `date`, `date_from`,
        `date_to`).

        Retourne :
          - `count` : nombre de lignes agrégées
          - `totals` : somme des compteurs et montants
          - `average_basket` : **recalculé** comme
            `total_gross_revenue / total_transactions` (et non une moyenne
            de moyennes)
          - `branches` : liste des `branch_id` concernées
        """
        qs = self.filter_queryset(self.get_queryset())

        agg = qs.aggregate(
            total_orders=Sum("orders_count"),
            total_pos=Sum("pos_sales_count"),
            total_gross=Sum("gross_revenue"),
            total_net=Sum("net_revenue"),
            total_discounts=Sum("discounts_total"),
            total_refunds=Sum("refunds_total"),
            total_new_customers=Sum("new_customers_count"),
        )

        total_orders = agg["total_orders"] or 0
        total_pos = agg["total_pos"] or 0
        total_tx = total_orders + total_pos

        total_gross = agg["total_gross"] or Decimal("0.000")
        total_net = agg["total_net"] or Decimal("0.000")
        total_discounts = agg["total_discounts"] or Decimal("0.000")
        total_refunds = agg["total_refunds"] or Decimal("0.000")
        total_new_customers = agg["total_new_customers"] or 0

        if total_tx > 0:
            avg_basket = (total_gross / total_tx).quantize(Decimal("0.001"))
        else:
            avg_basket = Decimal("0.000")

        branch_ids = [
            str(b) for b in qs.values_list("branch_id", flat=True).distinct()
        ]

        return Response({
            "date_from": request.query_params.get("date_from"),
            "date_to": request.query_params.get("date_to"),
            "branch": request.query_params.get("branch"),
            "count": qs.count(),
            "branches": branch_ids,
            "totals": {
                "orders_count": total_orders,
                "pos_sales_count": total_pos,
                "total_transactions": total_tx,
                "gross_revenue": str(total_gross),
                "net_revenue": str(total_net),
                "discounts_total": str(total_discounts),
                "refunds_total": str(total_refunds),
                "new_customers_count": total_new_customers,
                "average_basket": str(avg_basket),
            },
        })