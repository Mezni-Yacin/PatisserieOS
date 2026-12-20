"""Serializers subscriptions — plans & abonnements."""

from rest_framework import serializers

from .models import Plan, Subscription


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------
class PlanListSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = (
            "id",
            "code",
            "name",
            "monthly_price",
            "yearly_price",
            "trial_days",
            "is_active",
            "sort_order",
        )
        read_only_fields = fields


class PlanSerializer(serializers.ModelSerializer):
    """Plan complet (CRUD platform_admin)."""

    class Meta:
        model = Plan
        fields = (
            "id",
            "code",
            "name",
            "description",
            "monthly_price",
            "yearly_price",
            "trial_days",
            "max_branches",
            "max_users",
            "max_products",
            "features",
            "is_active",
            "sort_order",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_code(self, value):
        return value.lower().strip()


# ---------------------------------------------------------------------------
# Subscription
# ---------------------------------------------------------------------------
class SubscriptionListSerializer(serializers.ModelSerializer):
    plan_code = serializers.CharField(source="plan.code", read_only=True)
    tenant_slug = serializers.CharField(source="tenant.slug", read_only=True)

    class Meta:
        model = Subscription
        fields = (
            "id",
            "tenant",
            "tenant_slug",
            "plan",
            "plan_code",
            "billing_cycle",
            "status",
            "price_at_subscription",
            "starts_at",
            "ends_at",
            "auto_renew",
            "created_at",
        )
        read_only_fields = fields


class SubscriptionSerializer(serializers.ModelSerializer):
    """
    Abonnement complet.

    `tenant` : read_only (injecté depuis request.tenant).
    `price_at_subscription` : optionnel — calculé depuis le plan si absent.
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = Subscription
        fields = (
            "id",
            "tenant",
            "plan",
            "billing_cycle",
            "status",
            "price_at_subscription",
            "starts_at",
            "ends_at",
            "auto_renew",
            "cancelled_at",
            "notes",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        extra_kwargs = {
            "price_at_subscription": {"required": False},
        }

    def validate(self, attrs):
        # Si le status passe à CANCELLED, cancelled_at est requis
        status_value = attrs.get("status", getattr(self.instance, "status", None))
        cancelled_at = attrs.get("cancelled_at", getattr(self.instance, "cancelled_at", None))
        if status_value == "cancelled" and not cancelled_at:
            raise serializers.ValidationError(
                {"cancelled_at": "Un abonnement annulé doit avoir une date d'annulation."}
            )
        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )

        # Auto-compute price_at_subscription depuis le plan si absent
        if "price_at_subscription" not in validated_data:
            plan = validated_data["plan"]
            if validated_data.get("billing_cycle") == Subscription.BillingCycle.YEARLY:
                validated_data["price_at_subscription"] = plan.yearly_price
            else:
                validated_data["price_at_subscription"] = plan.monthly_price

        return Subscription.objects.create(tenant=tenant, **validated_data)