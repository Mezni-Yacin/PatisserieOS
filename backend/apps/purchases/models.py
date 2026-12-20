"""Achats fournisseurs : Purchase et PurchaseItem."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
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


# FIX: format du numéro de bon de commande.
PURCHASE_NUMBER_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9\-_/]{0,39}$",
    message=_(
        "Le numéro de bon de commande doit comporter 1-40 caractères "
        "alphanumériques (A-Z, 0-9, -, _, /)."
    ),
)


# FIX: transitions autorisées pour un bon de commande.
ALLOWED_PURCHASE_TRANSITIONS = {
    "draft": {"ordered", "cancelled"},
    "ordered": {"partially_received", "received", "cancelled"},
    "partially_received": {"received", "cancelled"},
    "received": set(),    # état terminal
    "cancelled": set(),   # état terminal
}


# ---------------------------------------------------------------------------
# Purchase
# ---------------------------------------------------------------------------
class Purchase(BranchAwareModel):
    """Bon de commande / Réception d'achat fournisseur."""

    class Status(models.TextChoices):
        DRAFT = "draft", _("Brouillon")
        ORDERED = "ordered", _("Commandé")
        PARTIALLY_RECEIVED = "partially_received", _("Partiellement reçu")
        RECEIVED = "received", _("Reçu")
        CANCELLED = "cancelled", _("Annulé")

    supplier = models.ForeignKey(
        "suppliers.Supplier",
        on_delete=models.PROTECT,
        related_name="purchases",
    )
    # FIX: validation de format du numéro.
    purchase_number = models.CharField(
        max_length=40,
        validators=[PURCHASE_NUMBER_VALIDATOR],
    )
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    order_date = models.DateField()
    expected_date = models.DateField(null=True, blank=True)
    received_date = models.DateField(null=True, blank=True)

    # FIX: validateurs sur tous les montants.
    subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    tax_total = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    notes = models.TextField(blank=True, max_length=2000)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_purchases",
    )

    class Meta:
        db_table = "purchases_purchase"
        # FIX: verbose_name + ordering manquants.
        verbose_name = _("Achat fournisseur")
        verbose_name_plural = _("Achats fournisseurs")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "purchase_number"],
                name="unique_purchase_num_per_tenant",
            ),
            # FIX: un bon RECEIVED doit avoir received_date.
            models.CheckConstraint(
                check=(
                    Q(status="received", received_date__isnull=False)
                    | ~Q(status="received")
                ),
                name="purchase_received_has_received_date",
            ),
        ]
        indexes = [
            # FIX: requêtes fréquentes.
            models.Index(fields=["tenant", "status"]),
            models.Index(fields=["tenant", "supplier"]),
            models.Index(fields=["tenant", "order_date"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"#{self.purchase_number} — {self.supplier.name} [{self.status}]"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence supplier ↔ tenant -----------------------------
        if self.supplier_id and self.tenant_id:
            try:
                supplier_tenant_id = self.supplier.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"supplier": _("Le fournisseur n'existe pas.")}
                )
            if supplier_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"supplier": _("Le fournisseur appartient à un autre tenant.")}
                )

        # --- 2. Cohérence comptable -------------------------------------
        # FIX: total_amount = subtotal + tax_total.
        expected_total = self.subtotal + self.tax_total
        if expected_total != self.total_amount:
            raise ValidationError(
                {
                    "total_amount": _(
                        "Incohérence comptable : total_amount attendu = "
                        "%(expected)s TND, reçu = %(actual)s TND."
                    )
                    % {"expected": expected_total, "actual": self.total_amount}
                }
            )

        # --- 3. Dates ---------------------------------------------------
        if self.order_date is None:
            raise ValidationError(
                {"order_date": _("La date de commande est obligatoire.")}
            )
        if self.expected_date and self.expected_date < self.order_date:
            raise ValidationError(
                {
                    "expected_date": _(
                        "La date de livraison prévue ne peut pas précéder "
                        "la date de commande."
                    )
                }
            )
        if self.received_date and self.received_date < self.order_date:
            raise ValidationError(
                {
                    "received_date": _(
                        "La date de réception ne peut pas précéder la date "
                        "de commande."
                    )
                }
            )

        # --- 4. Statut ↔ received_date ---------------------------------
        if self.status == self.Status.RECEIVED and not self.received_date:
            raise ValidationError(
                {
                    "received_date": _(
                        "Un achat reçu doit avoir une date de réception."
                    )
                }
            )
        if (
            self.status in (self.Status.DRAFT, self.Status.ORDERED)
            and self.received_date
        ):
            raise ValidationError(
                {
                    "received_date": _(
                        "Un achat non réceptionné ne peut pas avoir de date "
                        "de réception."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du numéro.
        if self.purchase_number:
            self.purchase_number = self.purchase_number.upper().strip()

        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Machine à états
    # -----------------------------------------------------------------------
    def can_transition_to(self, new_status: str) -> bool:
        """FIX: vérifie qu'une transition est autorisée."""
        return new_status in ALLOWED_PURCHASE_TRANSITIONS.get(self.status, set())

    def transition_to(
        self,
        new_status: str,
        *,
        received_date=None,
    ) -> None:
        """
        FIX: transition atomique avec gestion automatique de received_date.
        À appeler depuis un service d'achat.
        """
        if not self.can_transition_to(new_status):
            raise ValidationError(
                _("Transition d'achat invalide : %(current)s → %(new)s.")
                % {"current": self.status, "new": new_status}
            )

        self.status = new_status
        if (
            new_status in (self.Status.RECEIVED, self.Status.PARTIALLY_RECEIVED)
            and not self.received_date
        ):
            self.received_date = received_date or timezone.localdate()

        self.full_clean()
        self.save()


# ---------------------------------------------------------------------------
# PurchaseItem
# ---------------------------------------------------------------------------
class PurchaseItem(TenantAwareModel):
    """Ligne d'achat de matière première avec suivi de lot et DLC."""

    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.CASCADE,
        related_name="items",
    )
    ingredient = models.ForeignKey(
        "ingredients.Ingredient",
        on_delete=models.PROTECT,
        related_name="purchase_items",
    )
    # FIX: borne max pour éviter les quantités aberrantes.
    quantity_ordered = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[
            MinValueValidator(Decimal("0.001")),
            MaxValueValidator(Decimal("999999999.999")),
        ],
    )
    quantity_received = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[
            MinValueValidator(Decimal("0.000")),
            MaxValueValidator(Decimal("999999999.999")),
        ],
    )
    unit_cost = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    # FIX: validateur sur total_cost.
    total_cost = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    lot_number = models.CharField(max_length=60, blank=True, null=True, db_index=True)
    expiry_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "purchases_item"
        # FIX: verbose_name + ordering manquants.
        verbose_name = _("Ligne d'achat")
        verbose_name_plural = _("Lignes d'achat")
        ordering = ["created_at"]
        constraints = [
            # FIX: pas de doublon d'ingrédient dans un bon de commande.
            # (Un même ingrédient avec deux lots différents doit passer par
            # deux commandes ou un ajustement — pas deux lignes dans le même
            # bon, sinon la réception est ambiguë.)
            models.UniqueConstraint(
                fields=["purchase", "ingredient"],
                name="unique_ingredient_per_purchase",
            ),
            # FIX: quantity_received <= quantity_ordered (pas de sur-réception
            # silencieuse).
            models.CheckConstraint(
                check=Q(quantity_received__lte=models.F("quantity_ordered")),
                name="purchase_item_received_lte_ordered",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "purchase"]),
            models.Index(fields=["tenant", "ingredient"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return (
            f"{self.quantity_ordered} × {self.ingredient.sku} "
            f"@ {self.unit_cost} TND"
        )

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence purchase ↔ tenant + ingredient ↔ tenant -------
        if self.purchase_id:
            try:
                purchase_tenant_id = self.purchase.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"purchase": _("Le bon de commande n'existe pas.")}
                )
            if self.tenant_id and purchase_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"purchase": _("Le bon de commande appartient à un autre tenant.")}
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

        # --- 2. purchase.tenant == ingredient.tenant --------------------
        if self.purchase_id and self.ingredient_id:
            try:
                if self.purchase.tenant_id != self.ingredient.tenant_id:
                    raise ValidationError(
                        _(
                            "Le bon de commande et l'ingrédient appartiennent "
                            "à des tenants différents."
                        )
                    )
            except ObjectDoesNotExist:
                pass  # déjà géré

        # --- 3. Cohérence comptable de la ligne -------------------------
        # FIX: total_cost = quantity_ordered × unit_cost.
        if (
            self.quantity_ordered is not None
            and self.unit_cost is not None
            and self.total_cost is not None
        ):
            expected_total = self.quantity_ordered * self.unit_cost
            if expected_total != self.total_cost:
                raise ValidationError(
                    {
                        "total_cost": _(
                            "Incohérence comptable : total_cost attendu = "
                            "%(expected)s TND, reçu = %(actual)s TND."
                        )
                        % {"expected": expected_total, "actual": self.total_cost}
                    }
                )

        # --- 4. quantity_received <= quantity_ordered -------------------
        if (
            self.quantity_received is not None
            and self.quantity_ordered is not None
            and self.quantity_received > self.quantity_ordered
        ):
            raise ValidationError(
                {
                    "quantity_received": _(
                        "La quantité reçue ne peut pas dépasser la quantité "
                        "commandée."
                    )
                }
            )

        # --- 5. expiry_date >= received_date ----------------------------
        # NOTE: on ne peut pas valider strictement ici (received_date est sur
        # Purchase, pas sur la ligne), mais on peut vérifier que la DLC n'est
        # pas déjà passée au moment de la réception.
        if self.expiry_date and self.purchase_id:
            try:
                received_date = self.purchase.received_date
            except ObjectDoesNotExist:
                received_date = None
            if received_date and self.expiry_date < received_date:
                raise ValidationError(
                    {
                        "expiry_date": _(
                            "La DLC ne peut pas être antérieure à la date "
                            "de réception."
                        )
                    }
                )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du lot.
        if self.lot_number:
            self.lot_number = self.lot_number.strip().upper() or None

        # FIX: assigner tenant_id depuis le contexte/achat AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.purchase_id:
            self.tenant_id = self.purchase.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    @property
    def is_fully_received(self) -> bool:
        return self.quantity_received >= self.quantity_ordered

    @property
    def is_partially_received(self) -> bool:
        return 0 < self.quantity_received < self.quantity_ordered