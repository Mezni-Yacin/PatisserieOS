"""Paniers e-commerce / QR table : Cart et CartItem."""

from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import (
    BranchAwareModel,
    TenantAwareModel,
    get_current_tenant_id,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _cart_custom_image_path(instance: "CartItem", filename: str) -> str:
    """FIX: chemin d'upload isolé par tenant + panier."""
    return f"carts/{instance.tenant_id}/{instance.cart_id}/custom/{filename}"


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------
class Cart(BranchAwareModel):
    """Panier e-commerce ou QR table d'un client."""

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="carts",
    )
    session_key = models.CharField(max_length=100, blank=True, db_index=True)
    coupon = models.ForeignKey(
        "coupons.Coupon",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="carts",
    )
    notes = models.TextField(blank=True, max_length=2000)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "carts_cart"
        verbose_name = _("Panier")
        verbose_name_plural = _("Paniers")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tenant", "branch", "customer"]),
            # FIX: requête « paniers actifs d'un client ».
            models.Index(fields=["tenant", "customer", "expires_at"]),
            # FIX: requête « panier par session_key » (anonyme).
            models.Index(fields=["tenant", "session_key"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        owner = (
            f"customer={self.customer_id}"
            if self.customer_id
            else f"session={self.session_key}"
        )
        return f"Cart ({owner}) [{self.branch_id}]"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: un panier doit avoir un propriétaire (customer ou session_key).
        if not self.customer_id and not self.session_key:
            raise ValidationError(
                _("Un panier doit être rattaché à un client ou à une session.")
            )

        # FIX: cohérence coupon ↔ tenant (empêche la fuite cross-tenant).
        if self.coupon_id and self.tenant_id:
            try:
                coupon_tenant_id = self.coupon.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"coupon": _("Le coupon sélectionné n'existe pas.")}
                )
            if coupon_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"coupon": _("Le coupon appartient à un autre tenant.")}
                )

        # FIX: cohérence customer ↔ tenant.
        if self.customer_id and self.tenant_id:
            try:
                customer_tenant_id = self.customer.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"customer": _("Le client sélectionné n'existe pas.")}
                )
            if customer_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"customer": _("Le client appartient à un autre tenant.")}
                )

        # FIX: une expiration doit être dans le futur.
        if self.expires_at and self.expires_at <= timezone.now():
            raise ValidationError(
                {"expires_at": _("La date d'expiration doit être dans le futur.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id avant full_clean() (cohérent avec
        # BranchAwareModel.save() mais nécessaire AVANT full_clean()).
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    @property
    def is_empty(self) -> bool:
        return not self.items.exists()

    @property
    def is_expired(self) -> bool:
        return self.expires_at is not None and self.expires_at <= timezone.now()


# ---------------------------------------------------------------------------
# CartItem
# ---------------------------------------------------------------------------
class CartItem(TenantAwareModel):
    """Ligne d'article dans un panier."""

    cart = models.ForeignKey(
        Cart,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        "products.Product",
        on_delete=models.CASCADE,
        related_name="cart_items",
    )
    variant = models.ForeignKey(
        "product_variants.ProductVariant",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="cart_items",
    )
    # FIX: borne supérieure pour éviter les quantités aberrantes.
    quantity = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(9999)],
    )
    customization_selections = models.JSONField(default=list, blank=True)
    custom_message = models.CharField(max_length=200, blank=True)
    # FIX: upload isolé par tenant + panier.
    custom_image = models.ImageField(
        upload_to=_cart_custom_image_path,
        null=True,
        blank=True,
    )
    unit_price_snapshot = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    class Meta:
        db_table = "carts_cart_item"
        # FIX: verbose_name + ordering manquants.
        verbose_name = _("Article de panier")
        verbose_name_plural = _("Articles de panier")
        ordering = ["-created_at"]
        constraints = [
            # FIX: une seule ligne par (cart, product, variant).
            # Les ajouts répétés doivent incrémenter `quantity` côté service.
            models.UniqueConstraint(
                fields=["cart", "product", "variant"],
                name="unique_cart_product_variant",
            ),
        ]
        indexes = [
            # FIX: requête fréquente « le panier contient-il déjà ce produit ? ».
            models.Index(fields=["tenant", "cart", "product"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        variant_label = f" ({self.variant.sku})" if self.variant_id else ""
        return f"{self.quantity}× {self.product.slug}{variant_label}"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence cart ↔ tenant ---------------------------------
        if self.cart_id and self.tenant_id:
            try:
                cart_tenant_id = self.cart.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"cart": _("Le panier n'existe pas.")}
                )
            if cart_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"cart": _("Le panier appartient à un autre tenant.")}
                )

        # --- 2. Cohérence product ↔ tenant ------------------------------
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

        # --- 3. Cohérence variant ↔ product + tenant --------------------
        if self.variant_id:
            try:
                variant = self.variant
                variant_product_id = variant.product_id
                variant_tenant_id = variant.tenant_id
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

        # --- 4. customization_selections : liste ------------------------
        if self.customization_selections is None:
            raise ValidationError(
                {"customization_selections": _("La liste des sélections est obligatoire (peut être vide).")}
            )
        if not isinstance(self.customization_selections, list):
            raise ValidationError(
                {
                    "customization_selections": _(
                        "Les sélections de personnalisation doivent être une liste."
                    )
                }
            )

        # --- 5. custom_image requiert product_type=CUSTOM_CAKE ----------
        # FIX: une image personnalisée n'a de sens que pour un gâteau
        # personnalisable. Sinon, on rejette silencieusement côté service.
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

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/panier AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.cart_id:
            self.tenant_id = self.cart.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    @property
    def subtotal(self) -> Decimal:
        """FIX: sous-total de la ligne (quantité × prix unitaire snapshot)."""
        return (self.quantity or 0) * (self.unit_price_snapshot or Decimal("0.000"))