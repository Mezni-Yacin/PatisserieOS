"""Serializers Purchase et PurchaseItem."""

from decimal import Decimal

from rest_framework import serializers

from apps.branches.models import Branch
from apps.ingredients.models import Ingredient
from apps.suppliers.models import Supplier

from .models import Purchase, PurchaseItem


# ---------------------------------------------------------------------------
# Champs FK tenant-scoped
# ---------------------------------------------------------------------------
def _make_scoped_field(model_getter):
    class ScopedField(serializers.PrimaryKeyRelatedField):
        def __init__(self, **kwargs):
            kwargs.setdefault("queryset", model_getter().none())
            super().__init__(**kwargs)
        def get_queryset(self):
            return model_getter().all()
    return ScopedField


TenantScopedSupplierField = _make_scoped_field(lambda: Supplier.objects)
TenantScopedIngredientField = _make_scoped_field(lambda: Ingredient.objects)
TenantScopedBranchField = _make_scoped_field(lambda: Branch.objects)


class TenantScopedPurchaseField(serializers.PrimaryKeyRelatedField):
    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", Purchase.objects.none())
        super().__init__(**kwargs)
    def get_queryset(self):
        return Purchase.objects.all()


# ---------------------------------------------------------------------------
# PurchaseItem
# ---------------------------------------------------------------------------
class PurchaseItemListSerializer(serializers.ModelSerializer):
    ingredient_sku = serializers.CharField(
        source="ingredient.sku", read_only=True
    )
    ingredient_name = serializers.JSONField(
        source="ingredient.name", read_only=True
    )

    class Meta:
        model = PurchaseItem
        fields = (
            "id", "purchase", "ingredient", "ingredient_sku", "ingredient_name",
            "quantity_ordered", "quantity_received", "unit_cost", "total_cost",
            "lot_number", "expiry_date",
        )
        read_only_fields = fields


class PurchaseItemSerializer(serializers.ModelSerializer):
    """
    Ligne de bon d'achat.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `purchase` : writable + obligatoire (tenant-scoped)
    - `ingredient` : writable + obligatoire (tenant-scoped)
    - `quantity_ordered`, `unit_cost` : writables
    - `total_cost` : read_only (auto-computé = qty × unit_cost)
    - `quantity_received` : read_only (modifié uniquement via `receive` action)

    ⚠️ Invariant : la création/modification n'est possible que si le bon
    parent est en statut `DRAFT`. Vérifié dans `validate()` (défense
    principale) et dans `perform_create/update/destroy` (défense en profondeur).
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    purchase = TenantScopedPurchaseField(required=True)
    ingredient = TenantScopedIngredientField(required=True)
    total_cost = serializers.DecimalField(
        max_digits=12, decimal_places=3, read_only=True
    )

    class Meta:
        model = PurchaseItem
        fields = (
            "id", "tenant", "purchase", "ingredient",
            "quantity_ordered", "quantity_received", "unit_cost", "total_cost",
            "lot_number", "expiry_date",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "quantity_received", "total_cost",
            "created_at", "updated_at",
        )
        extra_kwargs = {
            "lot_number": {"required": False, "allow_null": True},
            "expiry_date": {"required": False, "allow_null": True},
        }

    # ------------------------------------------------------------------ #
    #  Validation
    # ------------------------------------------------------------------ #
    def validate(self, attrs):
        """
        FIX: empêche toute création/modification de ligne si le bon parent
        n'est pas en DRAFT. Sans ce check, `perform_create` sauvegardait
        sans condition → 201 au lieu de 400.
        """
        purchase = attrs.get("purchase") or getattr(
            self.instance, "purchase", None
        )
        if purchase is not None and purchase.status != Purchase.Status.DRAFT:
            raise serializers.ValidationError(
                {
                    "purchase": (
                        "Seul un bon en statut 'draft' accepte des "
                        "modifications de lignes."
                    )
                }
            )
        return attrs

    # ------------------------------------------------------------------ #
    #  Persistance
    # ------------------------------------------------------------------ #
    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        # FIX: quantize à 3 décimales (sinon 4 → DRF refuse)
        validated_data["total_cost"] = (
            validated_data["quantity_ordered"] * validated_data["unit_cost"]
        ).quantize(Decimal("0.001"))
        validated_data["quantity_received"] = Decimal("0.000")
        return PurchaseItem.objects.create(tenant=tenant, **validated_data)

    def update(self, instance, validated_data):
        # FIX: quantize à 3 décimales
        if "quantity_ordered" in validated_data or "unit_cost" in validated_data:
            qty = validated_data.get("quantity_ordered", instance.quantity_ordered)
            cost = validated_data.get("unit_cost", instance.unit_cost)
            validated_data["total_cost"] = (qty * cost).quantize(Decimal("0.001"))
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance


# ---------------------------------------------------------------------------
# Purchase read
# ---------------------------------------------------------------------------
class PurchaseListSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    items_count = serializers.IntegerField(source="items.count", read_only=True)

    class Meta:
        model = Purchase
        fields = (
            "id", "purchase_number", "supplier", "supplier_name",
            "branch", "branch_code", "status",
            "order_date", "expected_date", "received_date",
            "total_amount", "items_count", "created_at",
        )
        read_only_fields = fields


class PurchaseSerializer(serializers.ModelSerializer):
    """Bon d'achat complet — 100 % read-only (création via PurchaseCreateSerializer)."""

    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    created_by_email = serializers.CharField(
        source="created_by.email", read_only=True, default=None
    )
    items = PurchaseItemListSerializer(many=True, read_only=True)

    class Meta:
        model = Purchase
        fields = (
            "id", "tenant", "branch", "branch_code",
            "supplier", "supplier_name",
            "purchase_number", "status",
            "order_date", "expected_date", "received_date",
            "subtotal", "tax_total", "total_amount",
            "notes", "created_by", "created_by_email",
            "items", "created_at", "updated_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Purchase create (with nested items)
# ---------------------------------------------------------------------------
class PurchaseItemCreateSerializer(serializers.Serializer):
    ingredient = TenantScopedIngredientField(required=True)
    quantity_ordered = serializers.DecimalField(
        max_digits=12, decimal_places=3, min_value=Decimal("0.001")
    )
    unit_cost = serializers.DecimalField(
        max_digits=12, decimal_places=3, min_value=Decimal("0.000")
    )
    lot_number = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=60
    )
    expiry_date = serializers.DateField(required=False, allow_null=True)


class PurchaseCreateSerializer(serializers.Serializer):
    """Body de POST /purchases/ — avec `items` nested."""

    supplier = TenantScopedSupplierField(required=True)
    branch = TenantScopedBranchField(required=True)
    purchase_number = serializers.CharField(max_length=40)
    order_date = serializers.DateField()
    expected_date = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(
        required=False, allow_blank=True, max_length=2000
    )
    items = PurchaseItemCreateSerializer(
        many=True, required=False, allow_empty=True
    )

    def validate_items(self, value):
        # Pas de doublon d'ingrédient dans un même bon
        ingredients = [item["ingredient"].pk for item in value]
        if len(set(ingredients)) != len(ingredients):
            raise serializers.ValidationError(
                "Un ingrédient ne peut apparaître qu'une seule fois dans un bon."
            )
        return value


# ---------------------------------------------------------------------------
# Purchase actions input
# ---------------------------------------------------------------------------
class ReceivePurchaseItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    quantity = serializers.DecimalField(
        max_digits=12, decimal_places=3, min_value=Decimal("0.001")
    )
    lot_number = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=60
    )
    expiry_date = serializers.DateField(required=False, allow_null=True)


class ReceivePurchaseSerializer(serializers.Serializer):
    """Body de POST /purchases/{id}/receive/."""

    items = serializers.ListField(
        child=ReceivePurchaseItemSerializer(),
        required=True,
        allow_empty=False,
    )


class CancelPurchaseSerializer(serializers.Serializer):
    """Body de POST /purchases/{id}/cancel/."""

    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)