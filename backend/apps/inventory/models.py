"""Inventaire : InventoryItem, StockMovement, Recipe, RecipeItem."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
)
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import (
    BranchAwareModel,
    TenantAwareModel,
    get_current_tenant_id,
)


# FIX: référentiel des types de mouvements « entrants » (delta > 0)
# et « sortants » (delta < 0). L'ajustement accepte les deux sens.
INBOUND_TYPES = {"purchase_in", "transfer_in"}
OUTBOUND_TYPES = {
    "production_out",
    "sale_out",
    "waste",
    "transfer_out",
}


# ---------------------------------------------------------------------------
# InventoryItem
# ---------------------------------------------------------------------------
class InventoryItem(BranchAwareModel):
    """Stock d'un ingrédient dans une succursale (avec gestion de lots et DLC/DLUO)."""

    ingredient = models.ForeignKey(
        "ingredients.Ingredient",
        on_delete=models.PROTECT,
        related_name="inventory_items",
    )
    # FIX: pas de stock négatif (physiquement impossible).
    quantity_on_hand = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    reserved_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    reorder_level = models.DecimalField(
        _("Seuil d'alerte"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    unit_cost = models.DecimalField(
        _("Coût unitaire (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    lot_number = models.CharField(max_length=60, blank=True, null=True, db_index=True)
    expiry_date = models.DateField(
        _("Date de péremption (DLC)"),
        null=True,
        blank=True,
        db_index=True,
    )

    class Meta:
        db_table = "inventory_item"
        verbose_name = _("Article en stock")
        verbose_name_plural = _("Articles en stock")
        # FIX: ordre déterministe (DLC la plus proche en premier pour FIFO).
        ordering = ["expiry_date", "-created_at"]
        constraints = [
            # FIX: 1 lot unique par branche quand lot_number renseigné.
            models.UniqueConstraint(
                fields=["branch", "ingredient", "lot_number"],
                condition=Q(lot_number__isnull=False) & ~Q(lot_number=""),
                name="unique_ingredient_lot_per_branch",
            ),
            # FIX: 1 seul InventoryItem sans lot par (branch, ingredient).
            # Empêche les doublons NULL (NULLs distincts en PG).
            models.UniqueConstraint(
                fields=["branch", "ingredient"],
                condition=Q(lot_number__isnull=True) | Q(lot_number=""),
                name="unique_ingredient_no_lot_per_branch",
            ),
            # FIX: reserved <= on_hand (pas de surréservation).
            models.CheckConstraint(
                check=Q(reserved_quantity__lte=models.F("quantity_on_hand")),
                name="inventory_reserved_lte_on_hand",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "branch", "expiry_date"]),
            # FIX: requête « stock d'un ingrédient dans la branche ».
            models.Index(fields=["tenant", "branch", "ingredient"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        lot = f" [lot {self.lot_number}]" if self.lot_number else ""
        return f"{self.ingredient.sku}{lot} — {self.quantity_on_hand} ({self.branch_id})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence ingredient ↔ tenant ---------------------------
        if self.ingredient_id and self.tenant_id:
            try:
                ingredient_tenant_id = self.ingredient.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"ingredient": _("L'ingrédient n'existe pas.")}
                )
            if ingredient_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"ingredient": _("L'ingrédient appartient à un autre tenant.")}
                )

        # --- 2. reserved <= on_hand (redondant CheckConstraint, message plus clair) ---
        if (
            self.quantity_on_hand is not None
            and self.reserved_quantity is not None
            and self.reserved_quantity > self.quantity_on_hand
        ):
            raise ValidationError(
                {
                    "reserved_quantity": _(
                        "La quantité réservée (%(reserved)s) ne peut pas "
                        "dépasser le stock physique (%(on_hand)s)."
                    )
                    % {
                        "reserved": self.reserved_quantity,
                        "on_hand": self.quantity_on_hand,
                    }
                }
            )

        # --- 3. DLC dans le passé (warning) ----------------------------
        # NOTE: une DLC passée n'est pas une erreur (réception d'un produit
        # déjà proche de la péremption), mais un produit périmé ne devrait
        # pas être ajouté au stock. Le service doit valider avant.
        # Ici : on accepte mais on documente.

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du lot.
        if self.lot_number:
            self.lot_number = self.lot_number.strip().upper() or None

        # FIX: assigner tenant_id avant full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# StockMovement
# ---------------------------------------------------------------------------
class StockMovement(BranchAwareModel):
    """Journal immuable et traçable de tous les mouvements de stock."""

    class MovementType(models.TextChoices):
        PURCHASE_IN = "purchase_in", _("Réception achat")
        PRODUCTION_OUT = "production_out", _("Consommation production")
        SALE_OUT = "sale_out", _("Sortie vente")
        ADJUSTMENT = "adjustment", _("Ajustement inventaire")
        WASTE = "waste", _("Perte / Péremption")
        TRANSFER_IN = "transfer_in", _("Transfert entrant")
        TRANSFER_OUT = "transfer_out", _("Transfert sortant")

    inventory_item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="movements",
    )
    movement_type = models.CharField(
        max_length=25,
        choices=MovementType.choices,
        db_index=True,
    )
    # FIX: borne pour éviter les valeurs aberrantes.
    quantity_delta = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[
            MinValueValidator(Decimal("-999999999.999")),
            MaxValueValidator(Decimal("999999999.999")),
        ],
    )
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    # FIX: borne pour balance_after.
    balance_after = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    reference_type = models.CharField(max_length=50, blank=True)
    reference_id = models.UUIDField(null=True, blank=True)
    reason = models.TextField(blank=True, max_length=1000)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    idempotency_key = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = "inventory_stock_movement"
        verbose_name = _("Mouvement de stock")
        verbose_name_plural = _("Mouvements de stock")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            # FIX: idempotence uniquement quand la clé est renseignée.
            models.UniqueConstraint(
                fields=["tenant", "idempotency_key"],
                condition=Q(idempotency_key__isnull=False),
                name="unique_stock_idemp_per_tenant",
            ),
        ]
        indexes = [
            # FIX: requêtes de rapport par type et par période.
            models.Index(fields=["tenant", "movement_type", "created_at"]),
            models.Index(fields=["tenant", "inventory_item", "created_at"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        sign = "+" if (self.quantity_delta or 0) > 0 else ""
        return f"{self.movement_type} {sign}{self.quantity_delta} → {self.balance_after}"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence inventory_item ↔ tenant + branch --------------
        if self.inventory_item_id:
            try:
                item = self.inventory_item
                item_tenant_id = item.tenant_id
                item_branch_id = item.branch_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"inventory_item": _("L'article en stock n'existe pas.")}
                )

            if self.tenant_id and item_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"inventory_item": _("L'article appartient à un autre tenant.")}
                )
            if self.branch_id and item_branch_id != self.branch_id:
                raise ValidationError(
                    {
                        "inventory_item": _(
                            "L'article appartient à une autre branche."
                        )
                    }
                )

        # --- 2. Signe du delta cohérent avec le type --------------------
        delta = self.quantity_delta
        if delta is not None:
            if self.movement_type in INBOUND_TYPES and delta <= 0:
                raise ValidationError(
                    {
                        "quantity_delta": _(
                            "Un mouvement entrant doit avoir un delta positif."
                        )
                    }
                )
            if self.movement_type in OUTBOUND_TYPES and delta >= 0:
                raise ValidationError(
                    {
                        "quantity_delta": _(
                            "Un mouvement sortant doit avoir un delta négatif."
                        )
                    }
                )
            if self.movement_type == self.MovementType.ADJUSTMENT and delta == 0:
                raise ValidationError(
                    {
                        "quantity_delta": _(
                            "Un ajustement doit avoir un delta non nul."
                        )
                    }
                )

        # --- 3. balance_after >= 0 --------------------------------------
        # FIX: après un mouvement sortant, le stock résiduel ne peut pas
        # être négatif.
        if self.balance_after is not None and self.balance_after < 0:
            raise ValidationError(
                {
                    "balance_after": _(
                        "Le solde après mouvement ne peut pas être négatif."
                    )
                }
            )

        # --- 4. reference_type / reference_id cohérents ----------------
        if self.reference_type and not self.reference_id:
            raise ValidationError(
                {"reference_id": _("reference_id est requis avec reference_type.")}
            )
        if self.reference_id and not self.reference_type:
            raise ValidationError(
                {"reference_type": _("reference_type est requis avec reference_id.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id/branch_id depuis inventory_item AVANT full_clean().
        if self.inventory_item_id:
            if self.tenant_id is None:
                self.tenant_id = self.inventory_item.tenant_id
            if self.branch_id is None:
                self.branch_id = self.inventory_item.branch_id
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# Recipe
# ---------------------------------------------------------------------------
class Recipe(TenantAwareModel):
    """Fiche technique / Recette liant un produit ou variante aux matières premières."""

    product = models.ForeignKey(
        "products.Product",
        on_delete=models.CASCADE,
        related_name="recipes",
    )
    variant = models.ForeignKey(
        "product_variants.ProductVariant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="recipes",
    )
    name = models.CharField(max_length=150)
    # FIX: borne max sur le rendement (évite les valeurs aberrantes).
    yield_quantity = models.DecimalField(
        _("Rendement (unités/parts)"),
        max_digits=10,
        decimal_places=3,
        default=Decimal("1.000"),
        validators=[
            MinValueValidator(Decimal("0.001")),
            MaxValueValidator(Decimal("9999999.999")),
        ],
    )
    instructions = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "inventory_recipe"
        verbose_name = _("Recette")
        verbose_name_plural = _("Recettes")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            # FIX: 1 recette par produit sans variante.
            models.UniqueConstraint(
                fields=["product"],
                condition=Q(variant__isnull=True),
                name="unique_recipe_per_product_no_variant",
            ),
            # FIX: 1 recette par couple (produit, variante).
            models.UniqueConstraint(
                fields=["product", "variant"],
                condition=Q(variant__isnull=False),
                name="unique_recipe_per_product_variant",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "product"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        variant_label = f" ({self.variant.sku})" if self.variant_id else ""
        return f"{self.name} — {self.product.slug}{variant_label}"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence product ↔ tenant ------------------------------
        if self.product_id and self.tenant_id:
            try:
                product_tenant_id = self.product.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"product": _("Le produit n'existe pas.")}
                )
            if product_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"product": _("Le produit appartient à un autre tenant.")}
                )

        # --- 2. Cohérence variant ↔ product + tenant --------------------
        if self.variant_id:
            try:
                variant = self.variant
                variant_product_id = variant.product_id
                variant_tenant_id = variant.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"variant": _("La variante n'existe pas.")}
                )
            if self.product_id and variant_product_id != self.product_id:
                raise ValidationError(
                    {
                        "variant": _(
                            "La variante n'appartient pas à ce produit."
                        )
                    }
                )
            if self.tenant_id and variant_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"variant": _("La variante appartient à un autre tenant.")}
                )

    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le produit.
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.product_id:
            self.tenant_id = self.product.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# RecipeItem
# ---------------------------------------------------------------------------
class RecipeItem(TenantAwareModel):
    """Ingrédient et quantité requise dans une recette."""

    recipe = models.ForeignKey(
        Recipe,
        on_delete=models.CASCADE,
        related_name="items",
    )
    ingredient = models.ForeignKey(
        "ingredients.Ingredient",
        on_delete=models.PROTECT,
        related_name="recipe_usages",
    )
    # FIX: borne max pour éviter les quantités aberrantes.
    quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[
            MinValueValidator(Decimal("0.001")),
            MaxValueValidator(Decimal("999999999.999")),
        ],
    )

    class Meta:
        db_table = "inventory_recipe_item"
        # FIX: verbose_name + ordering manquants.
        verbose_name = _("Ingrédient de recette")
        verbose_name_plural = _("Ingrédients de recette")
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["recipe", "ingredient"],
                name="unique_ingredient_per_recipe",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "recipe"]),
            models.Index(fields=["tenant", "ingredient"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"{self.quantity} {self.ingredient.unit} de {self.ingredient.sku}"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence recipe ↔ tenant + ingredient ↔ tenant --------
        if self.recipe_id:
            try:
                recipe_tenant_id = self.recipe.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"recipe": _("La recette n'existe pas.")}
                )
            if self.tenant_id and recipe_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"recipe": _("La recette appartient à un autre tenant.")}
                )

        if self.ingredient_id:
            try:
                ingredient_tenant_id = self.ingredient.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"ingredient": _("L'ingrédient n'existe pas.")}
                )
            if self.tenant_id and ingredient_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"ingredient": _("L'ingrédient appartient à un autre tenant.")}
                )

        # --- 2. recipe.tenant_id == ingredient.tenant_id ---------------
        if self.recipe_id and self.ingredient_id:
            try:
                if self.recipe.tenant_id != self.ingredient.tenant_id:
                    raise ValidationError(
                        _(
                            "La recette et l'ingrédient appartiennent à des "
                            "tenants différents."
                        )
                    )
            except ObjectDoesNotExist:
                pass  # déjà géré plus haut

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis la recette.
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.recipe_id:
            self.tenant_id = self.recipe.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)