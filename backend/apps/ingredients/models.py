"""Ingrédients / matières premières (Ingredient)."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


# FIX: validation du format SKU (1-50 caractères alphanumériques, -, _).
SKU_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9\-_]{0,49}$",
    message=_(
        "Le SKU doit comporter 1-50 caractères alphanumériques "
        "(A-Z, 0-9, -, _)."
    ),
)


class Ingredient(TenantAwareModel):
    """Matière première utilisée dans les recettes et gérée en stock (farine, pistache, beurre...)."""

    class Unit(models.TextChoices):
        GRAM = "g", _("Gramme (g)")
        KILOGRAM = "kg", _("Kilogramme (kg)")
        MILLILITER = "ml", _("Millilitre (ml)")
        LITER = "l", _("Litre (L)")
        PIECE = "pcs", _("Pièce")

    name = models.JSONField(default=dict)

    # FIX: validation de format du SKU.
    sku = models.CharField(
        max_length=50,
        validators=[SKU_VALIDATOR],
    )

    unit = models.CharField(
        max_length=10,
        choices=Unit.choices,
        default=Unit.KILOGRAM,
    )

    average_unit_cost = models.DecimalField(
        _("Coût unitaire moyen (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )

    # FIX: structure attendue : liste de codes allergènes (strings).
    allergen_info = models.JSONField(default=list, blank=True)

    # FIX: si renseigné, la durée de conservation doit être >= 1 jour.
    shelf_life_days = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )

    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "ingredients_ingredient"
        verbose_name = _("Ingrédient")
        verbose_name_plural = _("Ingrédients")
        # FIX: ordre déterministe et utile (SKU alphabétique).
        ordering = ["sku"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "sku"],
                name="unique_ingredient_sku_per_tenant",
            ),
        ]
        indexes = [
            # FIX: index pour la liste des ingrédients actifs d'un tenant.
            models.Index(fields=["tenant", "is_active"]),
        ]

    def __str__(self) -> str:
        # FIX: guard None + fallback multi-langue puis SKU.
        if isinstance(self.name, dict):
            label = (
                self.name.get("fr")
                or self.name.get("ar")
                or self.name.get("en")
            )
        else:
            label = str(self.name) if self.name else None
        return f"{label or self.sku} ({self.unit})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. name : au moins une langue ------------------------------
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom de l'ingrédient doit contenir au moins une langue.")}
            )

        # --- 2. sku non vide --------------------------------------------
        if not self.sku or not str(self.sku).strip():
            raise ValidationError(
                {"sku": _("Le SKU est obligatoire.")}
            )

        # --- 3. allergen_info : liste de strings uniques ----------------
        if self.allergen_info is None:
            raise ValidationError(
                {"allergen_info": _("La liste des allergènes est obligatoire (peut être vide).")}
            )
        if not isinstance(self.allergen_info, list):
            raise ValidationError(
                {"allergen_info": _("Doit être une liste de codes allergènes.")}
            )
        for item in self.allergen_info:
            if not isinstance(item, str) or not item.strip():
                raise ValidationError(
                    {"allergen_info": _("Chaque allergène doit être une chaîne non vide.")}
                )
        if len(set(self.allergen_info)) != len(self.allergen_info):
            raise ValidationError(
                {"allergen_info": _("Les allergènes doivent être uniques.")}
            )

        # --- 4. shelf_life_days ----------------------------------------
        # Le validateur MinValueValidator(1) est exécuté par full_clean(),
        # mais on garde un check explicite pour les appels directs à clean().
        if self.shelf_life_days is not None and self.shelf_life_days < 1:
            raise ValidationError(
                {"shelf_life_days": _("La durée de conservation doit être au moins 1 jour.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du SKU (majuscules + trim) pour rendre la
        # contrainte UniqueConstraint insensible à la casse.
        if self.sku:
            self.sku = self.sku.upper().strip()

        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        # FIX: exécute clean() + validateurs de champ + validate_unique
        # + validate_constraints.
        self.full_clean()

        super().save(*args, **kwargs)