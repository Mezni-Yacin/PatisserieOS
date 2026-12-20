"""Avis clients : Review."""

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


class Review(TenantAwareModel):
    """Avis et note client sur un produit ou une commande."""

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    product = models.ForeignKey(
        "products.Product",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="reviews",
    )
    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    # FIX: borne sur le commentaire (évite spam volumineux).
    comment = models.TextField(blank=True, max_length=5000)
    is_verified_purchase = models.BooleanField(default=False)
    is_approved = models.BooleanField(default=True, db_index=True)
    # FIX: borne sur la réponse.
    reply = models.TextField(blank=True, max_length=2000)
    replied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "reviews_review"
        verbose_name = _("Avis")
        verbose_name_plural = _("Avis")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            # FIX: pas de doublon d'avis par (customer, product) quand le
            # produit est renseigné.
            models.UniqueConstraint(
                fields=["customer", "product"],
                condition=Q(product__isnull=False),
                name="unique_review_per_customer_product",
            ),
            # FIX: pas de doublon d'avis par (customer, order) quand la
            # commande est renseignée.
            models.UniqueConstraint(
                fields=["customer", "order"],
                condition=Q(order__isnull=False),
                name="unique_review_per_customer_order",
            ),
            # FIX: un avis doit cibler au moins un produit ou une commande.
            models.CheckConstraint(
                check=(
                    Q(product__isnull=False)
                    | Q(order__isnull=False)
                ),
                name="review_has_target",
            ),
            # FIX: is_verified_purchase exige une commande.
            models.CheckConstraint(
                check=(
                    Q(is_verified_purchase=False)
                    | Q(is_verified_purchase=True, order__isnull=False)
                ),
                name="review_verified_requires_order",
            ),
            # FIX: reply ↔ replied_at cohérents.
            models.CheckConstraint(
                check=(
                    Q(reply="", replied_at__isnull=True)
                    | (~Q(reply="") & Q(replied_at__isnull=False))
                ),
                name="review_reply_has_replied_at",
            ),
            # FIX: rating entre 1 et 5 côté DB.
            models.CheckConstraint(
                check=Q(rating__gte=1, rating__lte=5),
                name="review_rating_range",
            ),
        ]
        indexes = [
            # FIX: requête « avis approuvés d'un produit ».
            models.Index(fields=["tenant", "product", "is_approved"]),
            # FIX: requête « avis d'un client ».
            models.Index(fields=["tenant", "customer"]),
            # FIX: requête « avis d'une commande ».
            models.Index(fields=["tenant", "order"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        target = (
            f"product={self.product_id}"
            if self.product_id
            else f"order={self.order_id}"
        )
        return f"Review {self.rating}/5 ({target})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Au moins un ciblage -------------------------------------
        if not self.product_id and not self.order_id:
            raise ValidationError(
                _(
                    "Un avis doit cibler au moins un produit ou une commande."
                )
            )

        # --- 2. Cohérence customer ↔ tenant -----------------------------
        if self.customer_id and self.tenant_id:
            try:
                cust_tenant_id = self.customer.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"customer": _("Le client n'existe pas.")}
                )
            if cust_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"customer": _("Le client appartient à un autre tenant.")}
                )

        # --- 3. Cohérence product ↔ tenant ------------------------------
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

        # --- 4. Cohérence order ↔ tenant + customer ---------------------
        if self.order_id:
            try:
                order = self.order
                order_tenant_id = order.tenant_id
                order_customer_id = order.customer_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"order": _("La commande n'existe pas.")}
                )

            if self.tenant_id and order_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"order": _("La commande appartient à un autre tenant.")}
                )

            # FIX: l'avis doit être laissé par le client de la commande.
            if self.customer_id and order_customer_id != self.customer_id:
                raise ValidationError(
                    {
                        "order": _(
                            "La commande n'appartient pas au client qui "
                            "laisse l'avis."
                        )
                    }
                )

        # --- 5. is_verified_purchase ↔ order ---------------------------
        if self.is_verified_purchase and not self.order_id:
            raise ValidationError(
                {
                    "is_verified_purchase": _(
                        "Un avis vérifié doit être lié à une commande."
                    )
                }
            )

        # --- 6. Cohérence reply ↔ replied_at ---------------------------
        if self.reply and not self.replied_at:
            raise ValidationError(
                {
                    "replied_at": _(
                        "Une réponse doit avoir une date de réponse."
                    )
                }
            )
        if self.replied_at and not self.reply:
            raise ValidationError(
                {
                    "reply": _(
                        "Une date de réponse doit être accompagnée d'une réponse."
                    )
                }
            )

        # --- 7. replied_at dans le futur -------------------------------
        if self.replied_at and self.replied_at > timezone.now():
            raise ValidationError(
                {
                    "replied_at": _(
                        "La date de réponse ne peut pas être dans le futur."
                    )
                }
            )

        # --- 8. rating entre 1 et 5 ------------------------------------
        if self.rating is not None and not (1 <= self.rating <= 5):
            raise ValidationError(
                {"rating": _("La note doit être comprise entre 1 et 5.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/client AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.customer_id:
            self.tenant_id = self.customer.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    def reply_to(self, message: str) -> None:
        """
        FIX: enregistre une réponse avec horodatage atomique.

        À appeler depuis un service (modération, back-office).
        """
        if not message or not message.strip():
            raise ValidationError(_("La réponse ne peut pas être vide."))
        self.reply = message.strip()
        self.replied_at = timezone.now()
        self.full_clean()
        self.save()