"""Serializers InventoryItem, StockMovement, Recipe, RecipeItem."""

from decimal import Decimal

from rest_framework import serializers

from apps.branches.models import Branch
from apps.ingredients.models import Ingredient
from apps.product_variants.models import ProductVariant
from apps.products.models import Product

from .models import InventoryItem, Recipe, RecipeItem, StockMovement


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


TenantScopedBranchField = _make_scoped_field(lambda: Branch.objects)
TenantScopedIngredientField = _make_scoped_field(lambda: Ingredient.objects)
TenantScopedProductField = _make_scoped_field(lambda: Product.objects)
TenantScopedVariantField = _make_scoped_field(lambda: ProductVariant.objects)
TenantScopedRecipeField = _make_scoped_field(lambda: Recipe.objects)


# ---------------------------------------------------------------------------
# InventoryItem
# ---------------------------------------------------------------------------
class InventoryItemListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listes."""

    ingredient_sku = serializers.CharField(
        source="ingredient.sku", read_only=True
    )
    ingredient_name = serializers.JSONField(
        source="ingredient.name", read_only=True
    )
    branch_code = serializers.CharField(source="branch.code", read_only=True)

    class Meta:
        model = InventoryItem
        fields = (
            "id", "ingredient", "ingredient_sku", "ingredient_name",
            "branch", "branch_code",
            "quantity_on_hand", "reserved_quantity", "reorder_level",
            "unit_cost", "lot_number", "expiry_date", "created_at",
        )
        read_only_fields = fields


class InventoryItemSerializer(serializers.ModelSerializer):
    """
    Article en stock.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `branch`, `ingredient` : writable + obligatoires (tenant-scoped)
    - `quantity_on_hand` : read_only (modifié via `StockService.adjust/waste`)
    - `reserved_quantity`, `reorder_level`, `unit_cost`, `lot_number`, `expiry_date`
      → writables (config)
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    branch = TenantScopedBranchField(required=True)
    ingredient = TenantScopedIngredientField(required=True)

    class Meta:
        model = InventoryItem
        fields = (
            "id", "tenant", "branch", "ingredient",
            "quantity_on_hand", "reserved_quantity", "reorder_level",
            "unit_cost", "lot_number", "expiry_date",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "quantity_on_hand", "created_at", "updated_at",
        )
        extra_kwargs = {
            "lot_number": {"required": False, "allow_null": True},
            "expiry_date": {"required": False, "allow_null": True},
        }

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return InventoryItem.objects.create(tenant=tenant, **validated_data)


# ---------------------------------------------------------------------------
# StockMovement (read-only)
# ---------------------------------------------------------------------------
class StockMovementListSerializer(serializers.ModelSerializer):
    inventory_item_sku = serializers.CharField(
        source="inventory_item.ingredient.sku", read_only=True
    )
    inventory_item_lot = serializers.CharField(
        source="inventory_item.lot_number", read_only=True, default=None
    )

    class Meta:
        model = StockMovement
        fields = (
            "id", "inventory_item", "inventory_item_sku", "inventory_item_lot",
            "movement_type", "quantity_delta", "balance_after",
            "reference_type", "reference_id", "created_at",
        )
        read_only_fields = fields


class StockMovementSerializer(serializers.ModelSerializer):
    """Mouvement de stock — 100 % read-only."""

    inventory_item_sku = serializers.CharField(
        source="inventory_item.ingredient.sku", read_only=True
    )
    inventory_item_lot = serializers.CharField(
        source="inventory_item.lot_number", read_only=True, default=None
    )
    performed_by_email = serializers.CharField(
        source="performed_by.email", read_only=True, default=None
    )

    class Meta:
        model = StockMovement
        fields = (
            "id", "tenant", "branch",
            "inventory_item", "inventory_item_sku", "inventory_item_lot",
            "movement_type", "quantity_delta", "balance_after",
            "unit_cost", "reference_type", "reference_id",
            "reason", "performed_by", "performed_by_email",
            "idempotency_key", "created_at", "updated_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Recipe
# ---------------------------------------------------------------------------
class RecipeItemReadSerializer(serializers.ModelSerializer):
    """Ingrédient de recette (nested dans Recipe)."""

    ingredient_sku = serializers.CharField(
        source="ingredient.sku", read_only=True
    )

    class Meta:
        model = RecipeItem
        fields = ("id", "ingredient", "ingredient_sku", "quantity")
        read_only_fields = fields


class RecipeListSerializer(serializers.ModelSerializer):
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    variant_sku = serializers.CharField(
        source="variant.sku", read_only=True, default=None
    )
    items_count = serializers.IntegerField(
        source="items.count", read_only=True
    )

    class Meta:
        model = Recipe
        fields = (
            "id", "product", "product_slug", "variant", "variant_sku",
            "name", "yield_quantity", "is_active", "items_count", "created_at",
        )
        read_only_fields = fields


class RecipeSerializer(serializers.ModelSerializer):
    """
    Recette complète (avec items nested).

    - `tenant` : read_only
    - `product`, `variant` : writables + tenant-scoped
    """

    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    product = TenantScopedProductField(required=True)
    variant = TenantScopedVariantField(
        required=False, allow_null=True, default=None
    )
    items = RecipeItemReadSerializer(many=True, read_only=True)

    class Meta:
        model = Recipe
        fields = (
            "id", "tenant", "product", "variant",
            "name", "yield_quantity", "instructions", "is_active",
            "items", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")
        extra_kwargs = {
            "instructions": {"required": False},
        }

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return Recipe.objects.create(tenant=tenant, **validated_data)


# ---------------------------------------------------------------------------
# RecipeItem
# ---------------------------------------------------------------------------
class RecipeItemListSerializer(serializers.ModelSerializer):
    recipe_name = serializers.CharField(source="recipe.name", read_only=True)
    ingredient_sku = serializers.CharField(
        source="ingredient.sku", read_only=True
    )

    class Meta:
        model = RecipeItem
        fields = (
            "id", "recipe", "recipe_name", "ingredient", "ingredient_sku",
            "quantity", "created_at",
        )
        read_only_fields = fields


class RecipeItemSerializer(serializers.ModelSerializer):
    tenant = serializers.PrimaryKeyRelatedField(read_only=True)
    recipe = TenantScopedRecipeField(required=True)
    ingredient = TenantScopedIngredientField(required=True)

    class Meta:
        model = RecipeItem
        fields = (
            "id", "tenant", "recipe", "ingredient",
            "quantity", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        return RecipeItem.objects.create(tenant=tenant, **validated_data)


# ---------------------------------------------------------------------------
# Actions input
# ---------------------------------------------------------------------------
class AdjustSerializer(serializers.Serializer):
    """Body de POST /inventory-items/{id}/adjust/."""

    new_quantity = serializers.DecimalField(
        max_digits=12, decimal_places=3, min_value=Decimal("0.000")
    )
    reason = serializers.CharField(required=True, min_length=1, max_length=1000)

    def validate_reason(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("La raison est obligatoire.")
        return value.strip()


class WasteSerializer(serializers.Serializer):
    """Body de POST /inventory-items/{id}/waste/."""

    quantity = serializers.DecimalField(
        max_digits=12, decimal_places=3, min_value=Decimal("0.001")
    )
    reason = serializers.CharField(required=True, min_length=1, max_length=1000)

    def validate_reason(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("La raison est obligatoire.")
        return value.strip()