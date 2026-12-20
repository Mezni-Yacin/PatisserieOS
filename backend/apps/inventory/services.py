"""Service stock — mouvements atomiques."""

from decimal import Decimal

from django.db import transaction
from django.utils.translation import gettext_lazy as _

from apps.core.exceptions import OutOfStockError


# Types entrants / sortants (cf. StockMovement.MovementType)
INBOUND_TYPES = {"purchase_in", "transfer_in"}
OUTBOUND_TYPES = {"production_out", "sale_out", "waste", "transfer_out"}


class StockService:
    """Opérations métier sur le stock."""

    @staticmethod
    def record_movement(
        *,
        inventory_item,
        movement_type: str,
        quantity_delta: Decimal,
        reference_type: str = "",
        reference_id=None,
        reason: str = "",
        performed_by=None,
        idempotency_key: str = "",
    ):
        """
        Enregistre un mouvement de stock.

        - Verrou `select_for_update` sur `InventoryItem`.
        - Vérifie que le solde ne devient pas négatif.
        - Crée un `StockMovement` immuable avec `balance_after`.
        - Met à jour `quantity_on_hand` de manière atomique.
        - Idempotent via `idempotency_key`.

        Lève `OutOfStockError` si le stock deviendrait négatif.
        """
        from apps.inventory.models import InventoryItem, StockMovement

        with transaction.atomic():
            # --- 1. Idempotence --------------------------------------
            if idempotency_key:
                existing = StockMovement.unscoped_objects.filter(
                    tenant_id=inventory_item.tenant_id,
                    idempotency_key=idempotency_key,
                ).first()
                if existing:
                    return existing

            # --- 2. Lock de l'item ----------------------------------
            item = (
                InventoryItem.unscoped_objects
                .select_for_update()
                .get(pk=inventory_item.pk)
            )

            # --- 3. Validation du signe ------------------------------
            if movement_type in INBOUND_TYPES and quantity_delta <= 0:
                raise ValueError(
                    f"Un mouvement '{movement_type}' doit avoir un delta positif."
                )
            if movement_type in OUTBOUND_TYPES and quantity_delta >= 0:
                raise ValueError(
                    f"Un mouvement '{movement_type}' doit avoir un delta négatif."
                )
            if quantity_delta == 0:
                raise ValueError("Le delta ne peut pas être zéro.")

            # --- 4. Calcul du nouveau solde -------------------------
            new_balance = item.quantity_on_hand + quantity_delta
            if new_balance < 0:
                raise OutOfStockError(
                    f"Stock insuffisant : {item.quantity_on_hand} disponible, "
                    f"{abs(quantity_delta)} demandé."
                )

            # --- 5. Création du mouvement ---------------------------
            movement = StockMovement.objects.create(
                tenant_id=item.tenant_id,
                branch_id=item.branch_id,
                inventory_item=item,
                movement_type=movement_type,
                quantity_delta=quantity_delta,
                balance_after=new_balance,
                unit_cost=item.unit_cost,
                reference_type=reference_type,
                reference_id=reference_id,
                reason=reason,
                performed_by=performed_by,
                idempotency_key=idempotency_key or None,
            )

            # --- 6. Mise à jour atomique du solde -------------------
            InventoryItem.unscoped_objects.filter(pk=item.pk).update(
                quantity_on_hand=new_balance
            )

            return movement

    # ------------------------------------------------------------------ #
    #  Ajustement (inventaire physique)
    # ------------------------------------------------------------------ #
    @staticmethod
    def adjust(
        *,
        inventory_item,
        new_quantity: Decimal,
        reason: str,
        performed_by=None,
    ):
        """Ajuste le stock à une quantité donnée (inventaire physique)."""
        delta = new_quantity - inventory_item.quantity_on_hand
        if delta == 0:
            raise ValueError("Aucun ajustement nécessaire (delta = 0).")

        return StockService.record_movement(
            inventory_item=inventory_item,
            movement_type="adjustment",
            quantity_delta=delta,
            reason=reason,
            performed_by=performed_by,
        )
    

class RecipeService:
    """Déduction de stock à partir des recettes."""

    @classmethod
    def consume_for_order(cls, order, *, performed_by=None):
        """
        Déduit les ingrédients consommés pour une commande.

        - Itère sur les `OrderItem` de la commande.
        - Pour chaque produit, cherche la recette active (produit + variante).
        - Calcule la quantité de chaque ingrédient nécessaire.
        - Déduit du stock (FIFO sur expiry_date).
        - Si stock insuffisant pour un ingrédient → rollback complet + `OutOfStockError`.

        Retourne la liste des `StockMovement` créés.
        """
        from apps.inventory.models import InventoryItem, Recipe
        from apps.orders.models import Order

        # 1. Agrège les besoins par ingrédient
        needed = {}  # {ingredient_id: Decimal}

        for item in order.items.select_related("product", "variant"):
            recipe = cls._find_recipe(item.product, item.variant)
            if recipe is None:
                continue  # produit non manufacturé → pas de déduction

            multiplier = item.quantity
            for ri in recipe.items.all():
                needed_qty = (ri.quantity / recipe.yield_quantity) * multiplier
                needed[ri.ingredient_id] = needed.get(ri.ingredient_id, Decimal("0")) + needed_qty

        if not needed:
            return []

        # 2. Consomme par ordre de péremption (FIFO)
        movements = []
        with transaction.atomic():
            for ingredient_id, qty_needed in needed.items():
                items = (
                    InventoryItem.unscoped_objects
                    .filter(
                        tenant_id=order.tenant_id,
                        branch_id=order.branch_id,
                        ingredient_id=ingredient_id,
                    )
                    .order_by("expiry_date", "created_at")
                )
                if not items.exists():
                    raise OutOfStockError(
                        f"Aucun stock pour l'ingrédient {ingredient_id}."
                    )

                remaining = qty_needed
                for inv in items:
                    if remaining <= 0:
                        break
                    available = inv.quantity_on_hand
                    if available <= 0:
                        continue
                    take = min(available, remaining)
                    movement = StockService.record_movement(
                        inventory_item=inv,
                        movement_type="production_out",
                        quantity_delta=-take,
                        reference_type="order",
                        reference_id=order.pk,
                        reason=f"Consommation commande {order.order_number}",
                        performed_by=performed_by,
                    )
                    movements.append(movement)
                    remaining -= take

                if remaining > 0:
                    raise OutOfStockError(
                        f"Stock insuffisant pour l'ingrédient {ingredient_id} : "
                        f"{remaining} manquant(s)."
                    )

        return movements

    @staticmethod
    def _find_recipe(product, variant):
        """Cherche la recette active pour un produit (+ variante optionnelle)."""
        from apps.inventory.models import Recipe

        qs = Recipe.objects.filter(product=product, is_active=True)
        if variant is not None:
            recipe = qs.filter(variant=variant).first()
            if recipe:
                return recipe
        return qs.filter(variant__isnull=True).first()