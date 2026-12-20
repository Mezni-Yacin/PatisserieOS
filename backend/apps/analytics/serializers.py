"""Serializers DailyBranchMetric."""

from decimal import Decimal

from rest_framework import serializers

from .models import DailyBranchMetric


class DailyBranchMetricSerializer(serializers.ModelSerializer):
    """
    Métrique journalière par branche (lecture seule).

    Tous les champs sont **read_only** : la donnée est calculée par Celery
    (`AnalyticsService.recompute_daily_metric`). L'API ne fait que la
    restituer pour les dashboards.

    `tenant` et `branch` sont sérialisés en `str` (PK UUID) grâce à
    `pk_field=UUIDField()` — pattern identique aux modules précédents.
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    branch = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    # FIX: recalcul côté API pour éviter la dérive entre `orders_count +
    # pos_sales_count` stocké et la somme exposée (le service doit maintenir
    # la cohérence, mais on expose une lecture fiable).
    total_transactions = serializers.IntegerField(read_only=True)

    class Meta:
        model = DailyBranchMetric
        fields = (
            "id", "tenant", "branch", "date",
            "orders_count", "pos_sales_count", "total_transactions",
            "gross_revenue", "net_revenue",
            "discounts_total", "refunds_total",
            "average_basket",
            "new_customers_count",
            "computed_at",
            "created_at", "updated_at",
        )
        read_only_fields = fields