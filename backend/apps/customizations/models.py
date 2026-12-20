"""Personnalisation de produits : groupes, options, liaisons produits."""

from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


# ---------------------------------------------------------------------------
# Customization
# ---------------------------------------------------------------------------
class Customization(TenantAwareModel):
    """
    Groupe d'options de personnalisation de gâteau
    (ex: Parfum génoise, Crème/Garniture, Glaçage, Texte, Photo comestible).
    """

    class InputType(models.TextChoices):
        SINGLE_CHOICE = "single_choice", _("Choix unique")
        MULTI_CHOICE = "multi_choice", _("Choix multiple")
        TEXT = "text", _("Texte personnalisé")
        IMAGE_UPLOAD = "image_upload", _("Photo comestible / Modèle")

    name = models.JSONField(default=dict)
    input_type = models.CharField(
        max_length=20,
        choices=InputType.choices,
        default=InputType.SINGLE_CHOICE,
    )
    is_required = models.BooleanField(default=False)
    max_selections = models.PositiveSmallIntegerField(default=1)
    sort_order = models.PositiveSmallIntegerField(default=0)
    # FIX: is_active indexé pour les requêtes fréquentes.
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "customization_group"
        verbose_name = _("Personnalisation")
        verbose_name_plural = _("Personnalisations")
        # FIX: tie-breaker pour garantir l'ordre.
        ordering = ["sort_order", "created_at"]
        indexes = [
            models.Index(fields=["tenant", "is_active"]),
        ]

    def __str__(self) -> str:
        # FIX: guard None + fallback multi-langue puis ID.
        if isinstance(self.name, dict):
            label = (
                self.name.get("fr")
                or self.name.get("ar")
                or self.name.get("en")
            )
        else:
            label = str(self.name) if self.name else None
        return label or f"Customization ({self.pk})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. name : au moins une langue ------------------------------
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom du groupe doit contenir au moins une langue.")}
            )

        # --- 2. Cohérence input_type ↔ max_selections -------------------
        # FIX: règles strictes pour éviter les configurations impossibles.
        if self.input_type == self.InputType.SINGLE_CHOICE:
            if self.max_selections != 1:
                raise ValidationError(
                    {
                        "max_selections": _(
                            "Un groupe 'choix unique' doit avoir max_selections=1."
                        )
                    }
                )
        elif self.input_type == self.InputType.MULTI_CHOICE:
            if self.max_selections < 2:
                raise ValidationError(
                    {
                        "max_selections": _(
                            "Un groupe 'choix multiple' doit autoriser "
                            "au moins 2 sélections."
                        )
                    }
                )
        elif self.input_type in (self.InputType.TEXT, self.InputType.IMAGE_UPLOAD):
            # FIX: TEXT/IMAGE_UPLOAD ne sont pas des choix → 1 saisie.
            if self.max_selections != 1:
                raise ValidationError(
                    {
                        "max_selections": _(
                            "Un groupe de type texte ou upload ne peut avoir "
                            "qu'une seule saisie (max_selections=1)."
                        )
                    }
                )

        # --- 3. is_required ↔ max_selections ----------------------------
        # FIX: un groupe obligatoire doit autoriser au moins 1 sélection.
        if self.is_required and self.max_selections < 1:
            raise ValidationError(
                {
                    "max_selections": _(
                        "Un groupe obligatoire doit autoriser au moins "
                        "1 sélection."
                    )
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


# ---------------------------------------------------------------------------
# CustomizationOption
# ---------------------------------------------------------------------------
class CustomizationOption(TenantAwareModel):
    """Choix disponible dans un groupe de personnalisation (avec supplément prix TND)."""

    customization = models.ForeignKey(
        Customization,
        on_delete=models.CASCADE,
        related_name="options",
    )
    name = models.JSONField(default=dict)
    extra_price = models.DecimalField(
        _("Supplément TTC (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "customization_option"
        verbose_name = _("Option de personnalisation")
        verbose_name_plural = _("Options de personnalisation")
        ordering = ["sort_order", "created_at"]
        constraints = [
            # FIX: une seule option par défaut par groupe.
            models.UniqueConstraint(
                fields=["customization"],
                condition=Q(is_default=True),
                name="unique_default_option_per_customization",
            ),
        ]
        indexes = [
            # FIX: requête fréquente « options actives du groupe X ».
            models.Index(fields=["tenant", "customization", "is_active"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        if isinstance(self.name, dict):
            label = (
                self.name.get("fr")
                or self.name.get("ar")
                or self.name.get("en")
            )
        else:
            label = str(self.name) if self.name else None
        return label or f"Option ({self.pk})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. name : au moins une langue ------------------------------
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom de l'option doit contenir au moins une langue.")}
            )

        # --- 2. Cohérence customization ↔ tenant ------------------------
        # FIX: empêche la fuite cross-tenant.
        if self.customization_id and self.tenant_id:
            try:
                cust_tenant_id = self.customization.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"customization": _("Le groupe de personnalisation n'existe pas.")}
                )
            if cust_tenant_id != self.tenant_id:
                raise ValidationError(
                    {
                        "customization": _(
                            "Le groupe de personnalisation appartient à un autre tenant."
                        )
                    }
                )

        # --- 3. is_default ↔ is_active ---------------------------------
        # FIX: une option par défaut doit être active.
        if self.is_default and not self.is_active:
            raise ValidationError(
                {"is_active": _("Une option par défaut doit être active.")}
            )

        # --- 4. Cohérence avec le type du groupe -----------------------
        # FIX: une option n'a de sens que pour SINGLE_CHOICE / MULTI_CHOICE.
        if self.customization_id:
            try:
                input_type = self.customization.input_type
            except ObjectDoesNotExist:
                input_type = None
            if input_type in (
                Customization.InputType.TEXT,
                Customization.InputType.IMAGE_UPLOAD,
            ):
                raise ValidationError(
                    {
                        "customization": _(
                            "Un groupe de type texte ou upload ne doit pas "
                            "avoir d'options de choix."
                        )
                    }
                )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/customization AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.customization_id:
            self.tenant_id = self.customization.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# ProductCustomization
# ---------------------------------------------------------------------------
class ProductCustomization(TenantAwareModel):
    """Liaison entre un Produit personnalisable et ses groupes d'options."""

    product = models.ForeignKey(
        "products.Product",
        on_delete=models.CASCADE,
        related_name="product_customizations",
    )
    customization = models.ForeignKey(
        Customization,
        on_delete=models.CASCADE,
        related_name="product_links",
    )
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "customization_product_link"
        verbose_name = _("Liaison produit ↔ personnalisation")
        verbose_name_plural = _("Liaisons produit ↔ personnalisation")
        # FIX: ordre déterministe.
        ordering = ["sort_order", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "customization"],
                name="unique_customization_per_product",
            ),
        ]
        indexes = [
            # FIX: requête fréquente « groupes de personnalisation du produit X ».
            models.Index(fields=["tenant", "product"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"{self.product.slug} ↔ {self.customization}"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: cohérence triple product ↔ customization ↔ self.tenant_id.
        # C'est LA faille critique de ce module : sans ce check, on peut
        # lier le produit d'un tenant aux options d'un autre.
        product_tenant_id = None
        cust_tenant_id = None

        if self.product_id:
            try:
                product_tenant_id = self.product.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"product": _("Le produit sélectionné n'existe pas.")}
                )

        if self.customization_id:
            try:
                cust_tenant_id = self.customization.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"customization": _("Le groupe de personnalisation n'existe pas.")}
                )

        if product_tenant_id is not None and cust_tenant_id is not None:
            if product_tenant_id != cust_tenant_id:
                raise ValidationError(
                    _("Le produit et le groupe de personnalisation appartiennent à des tenants différents.")
                )

        if self.tenant_id and product_tenant_id is not None:
            if self.tenant_id != product_tenant_id:
                raise ValidationError(
                    {"product": _("Le produit appartient à un autre tenant.")}
                )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id avant full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.product_id:
            self.tenant_id = self.product.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)