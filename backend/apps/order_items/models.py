"""Lignes de commande : OrderItem."""

from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
)
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


def _order_custom_image_path(instance: "OrderItem", filename: str) -> str:
    """FIX: chemin d'upload isolé par tenant + commande."""
    return f"orders/{instance.tenant_id}/{instance.order_id}/custom/{filename}"


class OrderItem(TenantAwareModel):
    """Ligne détaillée d'une commande avec snapshot immuable des prix et personnalisations."""

    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        "products.Product",
        on_delete=models.PROTECT,
        related_name="order_items",
    )
    variant = models.ForeignKey(
        "product_variants.ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="order_items",
    )

    product_name_snapshot = models.JSONField(default=dict)
    variant_name_snapshot = models.JSONField(default=dict, blank=True)

    # FIX: borne supérieure pour éviter les quantités aberrantes.
    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(9999)],
    )
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    customization_price = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    # FIX: taux de TVA borné [0, 100].
    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("19.00"),
        validators=[
            MinValueValidator(Decimal("0.00")),
            MaxValueValidator(Decimal("100.00")),
        ],
    )
    line_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    customization_data = models.JSONField(default=list, blank=True)
    custom_message = models.CharField(max_length=200, blank=True)
    # FIX: upload isolé par tenant + commande.
    custom_image = models.ImageField(
        upload_to=_order_custom_image_path,
        null=True,
        blank=True,
    )

    class Meta:
        db_table = "order_items_item"
        verbose_name = _("Ligne de commande")
        verbose_name_plural = _("Lignes de commande")
        # FIX: ordre déterministe (les lignes doivent être stables).
        ordering = ["created_at"]
        indexes = [
            # FIX: requête « lignes d'une commande » (déjà indexée par FK,
            # mais l'index composite couvre aussi product_id).
            models.Index(fields=["tenant", "order"]),
            models.Index(fields=["tenant", "product"]),
        ]

    def __str__(self) -> str:
        # FIX: robustesse si `order` n'est pas chargé.
        order_ref = (
            self.order.order_number if self.order_id else "?"
        )
        return f"{order_ref} x{self.quantity}"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def _check_tenant_consistency(
        self,
        related_obj,
        field_name: str,
        expected_tenant_id,
    ) -> None:
        """Helper : vérifie qu'un objet lié appartient au tenant attendu."""
        try:
            obj_tenant_id = related_obj.tenant_id
        except ObjectDoesNotExist:
            raise ValidationError(
                {field_name: _("La ressource liée n'existe pas.")}
            )
        if expected_tenant_id and obj_tenant_id != expected_tenant_id:
            raise ValidationError(
                {field_name: _("La ressource appartient à un autre tenant.")}
            )

    def clean(self):
        super().clean()

        # --- 1. Cohérence order ↔ tenant --------------------------------
        if self.order_id and self.tenant_id:
            self._check_tenant_consistency(self.order, "order", self.tenant_id)

        # --- 2. Cohérence product ↔ tenant ------------------------------
        if self.product_id and self.tenant_id:
            self._check_tenant_consistency(self.product, "product", self.tenant_id)

        # --- 3. Cohérence variant ↔ product + tenant --------------------
        if self.variant_id:
            try:
                variant = self.variant
                variant_tenant_id = variant.tenant_id
                variant_product_id = variant.product_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"variant": _("La variante n'existe pas.")}
                )

            # FIX: la variante doit appartenir au produit de la ligne.
            if self.product_id and variant_product_id != self.product_id:
                raise ValidationError(
                    {
                        "variant": _(
                            "La variante sélectionnée n'appartient pas à ce produit."
                        )
                    }
                )

            # FIX: la variante doit appartenir au même tenant.
            if self.tenant_id and variant_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"variant": _("La variante appartient à un autre tenant.")}
                )

        # --- 4. Cohérence comptable de la ligne -------------------------
        # FIX: line_total = quantity × (unit_price + customization_price).
        if (
            self.quantity is not None
            and self.unit_price is not None
            and self.customization_price is not None
            and self.line_total is not None
        ):
            expected = self.quantity * (
                self.unit_price + self.customization_price
            )
            if expected != self.line_total:
                raise ValidationError(
                    {
                        "line_total": _(
                            "Incohérence comptable : line_total attendu = "
                            "%(expected)s TND, reçu = %(actual)s TND."
                        )
                        % {"expected": expected, "actual": self.line_total}
                    }
                )

        # --- 5. Snapshots obligatoires ----------------------------------
        # FIX: le nom du produit est requis pour l'historique.
        if not isinstance(self.product_name_snapshot, dict) or not self.product_name_snapshot:
            raise ValidationError(
                {
                    "product_name_snapshot": _(
                        "Le snapshot du nom du produit est obligatoire."
                    )
                }
            )

        # --- 6. custom_image réservée aux gâteaux personnalisables ------
        # FIX: cohérent avec CartItem — l'upload n'a de sens que pour
        # product_type=CUSTOM_CAKE.
        if self.custom_image and self.product_id:
            try:
                product_type = self.product.product_type
            except ObjectDoesNotExist:
                product_type = None
            if product_type != "custom_cake":
                raise ValidationError(
                    {
                        "custom_image": _(
                            "Une image personnalisée ne peut être associée "
                            "qu'à un produit de type gâteau personnalisable."
                        )
                    }
                )

        # --- 7. customization_data : liste ------------------------------
        if self.customization_data is None:
            raise ValidationError(
                {"customization_data": _("La liste des personnalisations est obligatoire (peut être vide).")}
            )
        if not isinstance(self.customization_data, list):
            raise ValidationError(
                {
                    "customization_data": _(
                        "Les personnalisations doivent être une liste."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/order AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.order_id:
            self.tenant_id = self.order.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    @property
    def effective_unit_price(self) -> Decimal:
        """Prix unitaire effectif (produit + personnalisation)."""
        return (self.unit_price or Decimal("0.000")) + (
            self.customization_price or Decimal("0.000")
        )