"""Promotions automatiques : Promotion."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.signals import m2m_changed
from django.dispatch import receiver
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


MAX_DISCOUNT = Decimal("999999999.999")


class Promotion(TenantAwareModel):
    """Campagne promotionnelle automatique sur catégories ou produits."""

    class DiscountType(models.TextChoices):
        PERCENTAGE = "percentage", _("Pourcentage (%)")
        FIXED_AMOUNT = "fixed_amount", _("Montant fixe (TND)")

    name = models.JSONField(default=dict)
    description = models.JSONField(default=dict, blank=True)

    discount_type = models.CharField(
        max_length=20,
        choices=DiscountType.choices,
        default=DiscountType.PERCENTAGE,
    )
    discount_value = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[
            MinValueValidator(Decimal("0.001")),
            MaxValueValidator(MAX_DISCOUNT),
        ],
    )
    min_order_amount = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[
            MinValueValidator(Decimal("0.000")),
            MaxValueValidator(MAX_DISCOUNT),
        ],
    )

    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()

    applicable_categories = models.ManyToManyField(
        "categories.Category",
        blank=True,
        related_name="promotions",
    )
    applicable_products = models.ManyToManyField(
        "products.Product",
        blank=True,
        related_name="promotions",
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "promotions_promotion"
        verbose_name = _("Promotion")
        verbose_name_plural = _("Promotions")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            # FIX: ends_at > starts_at garanti côté DB.
            models.CheckConstraint(
                check=Q(ends_at__gt=F("starts_at")),
                name="promotion_ends_after_starts",
            ),
            # FIX: discount_value > 0 garanti côté DB.
            models.CheckConstraint(
                check=Q(discount_value__gt=0),
                name="promotion_discount_positive",
            ),
            # FIX: pourcentage <= 100 (les montants fixes restent libres).
            models.CheckConstraint(
                check=(
                    Q(discount_type="fixed_amount")
                    | Q(discount_value__lte=100)
                ),
                name="promotion_percentage_lte_100",
            ),
            # FIX: min_order_amount >= 0.
            models.CheckConstraint(
                check=Q(min_order_amount__gte=0),
                name="promotion_min_order_non_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "is_active", "starts_at", "ends_at"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant + fallback multi-langue.
        if isinstance(self.name, dict):
            label = (
                self.name.get("fr")
                or self.name.get("ar")
                or self.name.get("en")
            )
        else:
            label = str(self.name) if self.name else None
        return label or f"Promotion ({self.pk})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. name : au moins une langue ------------------------------
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom de la promotion doit contenir au moins une langue.")}
            )

        # --- 2. description : dict -------------------------------------
        if self.description is not None and not isinstance(self.description, dict):
            raise ValidationError(
                {"description": _("La description doit être un objet JSON.")}
            )

        # --- 3. Cohérence temporelle ------------------------------------
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError(
                {
                    "ends_at": _(
                        "La date de fin doit être postérieure à la date de début."
                    )
                }
            )

        # --- 4. Cohérence du type de remise ----------------------------
        if self.discount_type == self.DiscountType.PERCENTAGE:
            if self.discount_value is not None and self.discount_value > 100:
                raise ValidationError(
                    {
                        "discount_value": _(
                            "Une remise en pourcentage ne peut pas dépasser 100 %."
                        )
                    }
                )

        # --- 5. Remise fixe > seuil minimum -----------------------------
        # FIX: avertit si une remise fixe dépasse le seuil minimum
        # (risque de prix négatif côté commande).
        if (
            self.discount_type == self.DiscountType.FIXED_AMOUNT
            and self.discount_value is not None
            and self.min_order_amount is not None
            and self.min_order_amount > 0
            and self.discount_value > self.min_order_amount
        ):
            raise ValidationError(
                {
                    "discount_value": _(
                        "Une remise fixe (%(discount)s TND) ne peut pas "
                        "dépasser le seuil minimum de commande (%(min)s TND)."
                    )
                    % {
                        "discount": self.discount_value,
                        "min": self.min_order_amount,
                    }
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    @property
    def is_currently_active(self) -> bool:
        """True si la promotion est active et dans sa fenêtre de validité."""
        now = timezone.now()
        return self.is_active and self.starts_at <= now < self.ends_at

    def validate_targets(self) -> None:
        """
        FIX: valide que la promotion cible au moins une catégorie ou un produit.

        ⚠️ Ne peut PAS être appelé dans `clean()` car les M2M ne sont
        disponibles qu'après `save()`. À appeler depuis un service
        (`PromotionService.activate_promotion`) ou depuis l'admin après
        la sauvegarde des M2M.
        """
        if not self.pk:
            return
        if not self.applicable_categories.exists() and not self.applicable_products.exists():
            raise ValidationError(
                _(
                    "Une promotion doit cibler au moins une catégorie ou "
                    "un produit."
                )
            )


# ---------------------------------------------------------------------------
# Validation cross-tenant des M2M
# ---------------------------------------------------------------------------
# NOTE: Django ne valide jamais les M2M dans full_clean(). Ces signaux
# vérifient que les catégories/produits ajoutés appartiennent au même tenant
# que la promotion.
# ---------------------------------------------------------------------------
@receiver(m2m_changed, sender=Promotion.applicable_categories.through)
def _validate_promotion_categories_tenant(sender, instance, action, pk_set, **kwargs):
    if action != "pre_add" or not pk_set or not instance.tenant_id:
        return
    model = instance.applicable_categories.model
    bad_exists = (
        model.unscoped_objects
        .filter(pk__in=pk_set)
        .exclude(tenant_id=instance.tenant_id)
        .exists()
    )
    if bad_exists:
        raise ValidationError(
            _("Une catégorie ciblée appartient à un autre tenant.")
        )


@receiver(m2m_changed, sender=Promotion.applicable_products.through)
def _validate_promotion_products_tenant(sender, instance, action, pk_set, **kwargs):
    if action != "pre_add" or not pk_set or not instance.tenant_id:
        return
    model = instance.applicable_products.model
    bad_exists = (
        model.unscoped_objects
        .filter(pk__in=pk_set)
        .exclude(tenant_id=instance.tenant_id)
        .exists()
    )
    if bad_exists:
        raise ValidationError(
            _("Un produit ciblé appartient à un autre tenant.")
        )