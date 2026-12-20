"""Serializers ProductionStatus et ProductionTask."""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.branches.models import Branch
from apps.order_items.models import OrderItem
from apps.orders.models import Order
from apps.product_variants.models import ProductVariant
from apps.products.models import Product

from .models import ProductionStatus, ProductionTask

User = get_user_model()


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped
#
# FIX: les PK de tous les modèles sont des UUID. Par défaut,
# `PrimaryKeyRelatedField.to_representation()` renvoie `value.pk` brut
# (un objet `UUID`), pas une `str`. En JSON c'est transparent (DRF encode
# UUID -> string), mais dans `resp.data` (tests Python) on obtient
# `UUID('...')` au lieu de `'...'`. On force donc `pk_field=UUIDField()`
# pour que la représentation soit toujours une string.
# ---------------------------------------------------------------------------
def _make_scoped_field(model_getter):
    class ScopedField(serializers.PrimaryKeyRelatedField):
        def __init__(self, **kwargs):
            kwargs.setdefault("queryset", model_getter().none())
            kwargs.setdefault("pk_field", serializers.UUIDField())
            super().__init__(**kwargs)

        def get_queryset(self):
            return model_getter().all()

    return ScopedField


TenantScopedBranchField = _make_scoped_field(lambda: Branch.objects)
TenantScopedProductField = _make_scoped_field(lambda: Product.objects)
TenantScopedVariantField = _make_scoped_field(lambda: ProductVariant.objects)
TenantScopedOrderField = _make_scoped_field(lambda: Order.objects)
TenantScopedOrderItemField = _make_scoped_field(lambda: OrderItem.objects)


class TenantScopedStatusField(serializers.PrimaryKeyRelatedField):
    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", ProductionStatus.objects.none())
        kwargs.setdefault("pk_field", serializers.UUIDField())
        super().__init__(**kwargs)

    def get_queryset(self):
        return ProductionStatus.objects.all()


# ---------------------------------------------------------------------------
# ProductionStatus
# ---------------------------------------------------------------------------
class ProductionStatusListSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductionStatus
        fields = (
            "id", "code", "name", "color", "sort_order",
            "is_initial", "is_final", "created_at",
        )
        read_only_fields = fields


class ProductionStatusSerializer(serializers.ModelSerializer):
    """
    Statut du workflow KDS.

    - `tenant` : read_only
    - `code` : déclaré explicitement en CharField (bypass `SlugValidator` de
      DRF car le modèle normalise lui-même via `slugify()` dans `save()`).
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    # FIX: bypass SlugField validator (le modèle fait slugify())
    code = serializers.CharField(max_length=40)

    class Meta:
        model = ProductionStatus
        fields = (
            "id", "tenant", "code", "name", "color", "sort_order",
            "is_initial", "is_final",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_name(self, value):
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError(
                "Le nom doit contenir au moins une langue."
            )
        return value

    def validate_code(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Le code est obligatoire.")
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return ProductionStatus.objects.create(tenant=tenant, **validated_data)


# ---------------------------------------------------------------------------
# ProductionTask
# ---------------------------------------------------------------------------
class ProductionTaskListSerializer(serializers.ModelSerializer):
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    status_code = serializers.CharField(source="status.code", read_only=True)
    assigned_chef_email = serializers.CharField(
        source="assigned_chef.email", read_only=True, default=None
    )
    order_number = serializers.CharField(
        source="order.order_number", read_only=True, default=None
    )

    # FIX: forcer les FK UUID en string dans resp.data.
    # NB: ne déclarer QUE les champs présents dans Meta.fields
    # (pas de `order_item` ni `variant` ici — ils ne sont pas exposés
    #  dans ce serializer de liste).
    branch = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    order = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    product = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    status = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    assigned_chef = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )

    class Meta:
        model = ProductionTask
        fields = (
            "id", "branch", "order", "order_number",
            "product", "product_slug", "quantity",
            "status", "status_code", "priority",
            "assigned_chef", "assigned_chef_email",
            "scheduled_start", "due_at",
            "started_at", "completed_at", "created_at",
        )
        read_only_fields = fields


class ProductionTaskSerializer(serializers.ModelSerializer):
    """
    Tâche de production.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `branch` : optionnel — auto-dérivé de `order.branch` si absent
    - `status` : optionnel — auto-assigné au statut initial du tenant si absent
    - `started_at` / `completed_at` : read_only (modifiés via `update_status`)
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    branch = TenantScopedBranchField(
        required=False, allow_null=True, default=None
    )
    product = TenantScopedProductField(required=True)
    variant = TenantScopedVariantField(
        required=False, allow_null=True, default=None
    )
    order = TenantScopedOrderField(
        required=False, allow_null=True, default=None
    )
    order_item = TenantScopedOrderItemField(
        required=False, allow_null=True, default=None
    )
    status = TenantScopedStatusField(required=False)
    assigned_chef = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=False, allow_null=True, default=None,
        pk_field=serializers.UUIDField(),
    )

    class Meta:
        model = ProductionTask
        fields = (
            "id", "tenant", "branch", "order", "order_item",
            "product", "variant", "quantity", "status", "priority",
            "assigned_chef", "scheduled_start", "due_at",
            "started_at", "completed_at", "notes",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "started_at", "completed_at",
            "created_at", "updated_at",
        )
        extra_kwargs = {
            "scheduled_start": {"required": False, "allow_null": True},
            "due_at": {"required": False, "allow_null": True},
            "notes": {"required": False, "allow_blank": True},
        }

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        validated_data["tenant"] = tenant

        # FIX: auto-dériver `branch` depuis `order.branch` si absent
        if (
            validated_data.get("branch") is None
            and validated_data.get("order") is not None
        ):
            validated_data["branch"] = validated_data["order"].branch

        if validated_data.get("branch") is None:
            raise serializers.ValidationError(
                {"branch": "Fournissez `branch` ou `order`."}
            )

        # FIX: auto-assigner le statut initial du tenant si absent
        if validated_data.get("status") is None:
            initial = ProductionStatus.objects.filter(
                tenant_id=tenant.id, is_initial=True
            ).first()
            if initial is None:
                raise serializers.ValidationError(
                    {
                        "status": (
                            "Aucun statut initial configuré pour ce tenant. "
                            "Créez-en un avec is_initial=True."
                        )
                    }
                )
            validated_data["status"] = initial

        return ProductionTask.objects.create(**validated_data)


# ---------------------------------------------------------------------------
# Actions input
# ---------------------------------------------------------------------------
class AssignTaskSerializer(serializers.Serializer):
    """Body de POST /production-tasks/{id}/assign/."""

    chef = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=True,
        pk_field=serializers.UUIDField(),
    )


class UpdateTaskStatusSerializer(serializers.Serializer):
    """Body de POST /production-tasks/{id}/update-status/."""

    status = TenantScopedStatusField(required=True)