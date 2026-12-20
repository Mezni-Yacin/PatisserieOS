"""Production : ProductionStatus (workflow KDS) et ProductionTask."""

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
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from apps.core.models import (
    BranchAwareModel,
    TenantAwareModel,
    get_current_tenant_id,
)


# FIX: validation de couleur hexadécimale #RRGGBB.
HEX_COLOR_VALIDATOR = RegexValidator(
    regex=r"^#[0-9A-Fa-f]{6}$",
    message=_("Couleur hexadécimale attendue au format #RRGGBB."),
)


# ---------------------------------------------------------------------------
# ProductionStatus
# ---------------------------------------------------------------------------
class ProductionStatus(TenantAwareModel):
    """Étape configurable du workflow de préparation en laboratoire (KDS)."""

    # FIX: normalisation via slugify dans save().
    code = models.SlugField(max_length=40)
    name = models.JSONField(default=dict)
    # FIX: validation du format hexadécimal.
    color = models.CharField(
        max_length=7,
        default="#3B82F6",
        validators=[HEX_COLOR_VALIDATOR],
    )
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_initial = models.BooleanField(default=False)
    is_final = models.BooleanField(default=False)

    class Meta:
        db_table = "production_status"
        verbose_name = _("Statut de production")
        verbose_name_plural = _("Statuts de production")
        # FIX: tie-breaker pour un ordre déterministe.
        ordering = ["sort_order", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "code"],
                name="unique_prod_status_per_tenant",
            ),
            # FIX: un seul statut initial par tenant.
            models.UniqueConstraint(
                fields=["tenant"],
                condition=Q(is_initial=True),
                name="unique_initial_prod_status_per_tenant",
            ),
            # FIX: un seul statut final par tenant.
            models.UniqueConstraint(
                fields=["tenant"],
                condition=Q(is_final=True),
                name="unique_final_prod_status_per_tenant",
            ),
            # FIX: un statut ne peut pas être à la fois initial et final.
            models.CheckConstraint(
                check=~(Q(is_initial=True) & Q(is_final=True)),
                name="prod_status_not_initial_and_final",
            ),
        ]
        indexes = [
            # FIX: requête « statut initial/final du tenant ».
            models.Index(fields=["tenant", "is_initial"]),
            models.Index(fields=["tenant", "is_final"]),
        ]

    def __str__(self) -> str:
        return self.code

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: name doit contenir au moins une langue.
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom du statut doit contenir au moins une langue.")}
            )

        # FIX: code non vide.
        if not self.code or not str(self.code).strip():
            raise ValidationError(
                {"code": _("Le code du statut est obligatoire.")}
            )

        # FIX: un statut ne peut pas être initial ET final.
        if self.is_initial and self.is_final:
            raise ValidationError(
                {
                    "is_final": _(
                        "Un statut ne peut pas être à la fois initial et final."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du code (slugify).
        if self.code:
            self.code = slugify(self.code.lower().strip())
        elif self.name:
            # Génération auto depuis la première langue.
            for lang in ("fr", "ar", "en"):
                if isinstance(self.name, dict) and self.name.get(lang):
                    self.code = slugify(self.name[lang])
                    break

        # FIX: normalisation de la couleur (majuscules).
        if self.color:
            self.color = self.color.upper().strip()

        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# ProductionTask
# ---------------------------------------------------------------------------
class ProductionTask(BranchAwareModel):
    """Tâche de préparation pâtissière (issue d'une commande ou d'un réassort vitrine)."""

    class Priority(models.TextChoices):
        LOW = "low", _("Basse")
        NORMAL = "normal", _("Normale")
        HIGH = "high", _("Haute")
        URGENT = "urgent", _("Urgente")

    order = models.ForeignKey(
        "orders.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="production_tasks",
    )
    order_item = models.ForeignKey(
        "order_items.OrderItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="production_tasks",
    )
    product = models.ForeignKey(
        "products.Product",
        on_delete=models.PROTECT,
        related_name="production_tasks",
    )
    variant = models.ForeignKey(
        "product_variants.ProductVariant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="production_tasks",
    )
    # FIX: borne max.
    quantity = models.PositiveIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(9999)],
    )
    status = models.ForeignKey(
        ProductionStatus,
        on_delete=models.PROTECT,
        related_name="tasks",
    )
    priority = models.CharField(
        max_length=15,
        choices=Priority.choices,
        default=Priority.NORMAL,
        db_index=True,
    )

    assigned_chef = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="production_tasks",
    )
    scheduled_start = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    # FIX: notes borné.
    notes = models.TextField(blank=True, max_length=2000)

    class Meta:
        db_table = "production_task"
        # FIX: verbose_name + ordering manquants.
        verbose_name = _("Tâche de production")
        verbose_name_plural = _("Tâches de production")
        ordering = ["-created_at"]
        constraints = [
            # FIX: scheduled_start <= due_at quand les deux sont renseignés.
            models.CheckConstraint(
                check=(
                    Q(scheduled_start__isnull=True)
                    | Q(due_at__isnull=True)
                    | Q(scheduled_start__lte=models.F("due_at"))
                ),
                name="production_task_scheduled_lte_due",
            ),
            # FIX: started_at <= completed_at quand les deux sont renseignés.
            models.CheckConstraint(
                check=(
                    Q(started_at__isnull=True)
                    | Q(completed_at__isnull=True)
                    | Q(started_at__lte=models.F("completed_at"))
                ),
                name="production_task_started_lte_completed",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "branch", "status", "due_at"]),
            # FIX: requête « tâches du chef X ».
            models.Index(fields=["tenant", "assigned_chef", "status"]),
            # FIX: requête « tâches d'un produit ».
            models.Index(fields=["tenant", "product"]),
            # FIX: requête « tâches d'une commande ».
            models.Index(fields=["tenant", "order"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        ref = self.order.order_number if self.order_id else "stock"
        return f"Task {self.quantity}× {self.product.slug} [{self.status.code}] ({ref})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def _get_related_tenant_id(self, obj, field_name: str):
        """Retourne le tenant_id d'un objet lié, avec message clair."""
        try:
            return obj.tenant_id
        except ObjectDoesNotExist:
            raise ValidationError(
                {field_name: _("La ressource liée n'existe pas.")}
            )

    def clean(self):
        super().clean()

        # --- 1. Cohérence tenant de toutes les FK -----------------------
        for field_name in ("order", "order_item", "product", "variant", "status"):
            related_id = getattr(self, f"{field_name}_id", None)
            if not related_id:
                continue
            obj = getattr(self, field_name)
            obj_tenant_id = self._get_related_tenant_id(obj, field_name)
            if self.tenant_id and obj_tenant_id != self.tenant_id:
                raise ValidationError(
                    {field_name: _(f"La ressource '{field_name}' appartient à un autre tenant.")}
                )

        # --- 2. Cohérence order ↔ branch --------------------------------
        if self.order_id and self.branch_id:
            try:
                order_branch_id = self.order.branch_id
            except ObjectDoesNotExist:
                order_branch_id = None
            if order_branch_id and order_branch_id != self.branch_id:
                raise ValidationError(
                    {"order": _("La commande appartient à une autre branche.")}
                )

        # --- 3. Cohérence order ↔ order_item ----------------------------
        if self.order_id and self.order_item_id:
            try:
                order_item_order_id = self.order_item.order_id
            except ObjectDoesNotExist:
                order_item_order_id = None
            if order_item_order_id and order_item_order_id != self.order_id:
                raise ValidationError(
                    {
                        "order_item": _(
                            "La ligne de commande n'appartient pas à la "
                            "commande indiquée."
                        )
                    }
                )

        # --- 4. Cohérence variant ↔ product -----------------------------
        if self.variant_id and self.product_id:
            try:
                variant_product_id = self.variant.product_id
            except ObjectDoesNotExist:
                variant_product_id = None
            if variant_product_id and variant_product_id != self.product_id:
                raise ValidationError(
                    {
                        "variant": _(
                            "La variante n'appartient pas au produit indiqué."
                        )
                    }
                )

        # --- 5. Cohérence temporelle ------------------------------------
        if self.scheduled_start and self.due_at:
            if self.scheduled_start > self.due_at:
                raise ValidationError(
                    {
                        "scheduled_start": _(
                            "La date de début planifiée ne peut pas dépasser "
                            "la date d'échéance."
                        )
                    }
                )
        if self.started_at and self.completed_at:
            if self.started_at > self.completed_at:
                raise ValidationError(
                    {
                        "completed_at": _(
                            "La date de fin ne peut pas précéder la date de "
                            "début."
                        )
                    }
                )

        # --- 6. Cohérence completed_at ↔ status.is_final ----------------
        if self.status_id:
            try:
                is_final = self.status.is_final
            except ObjectDoesNotExist:
                is_final = False
            if is_final and not self.completed_at:
                raise ValidationError(
                    {
                        "completed_at": _(
                            "Une tâche dans un statut final doit avoir une "
                            "date de fin."
                        )
                    }
                )
            if not is_final and self.completed_at:
                raise ValidationError(
                    {
                        "completed_at": _(
                            "Une tâche non finalisée ne peut pas avoir de "
                            "date de fin."
                        )
                    }
                )

        # --- 7. started_at dans le futur --------------------------------
        if self.started_at and self.started_at > timezone.now():
            raise ValidationError(
                {
                    "started_at": _(
                        "La date de début ne peut pas être dans le futur."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/produit AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.product_id:
            self.tenant_id = self.product.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    @property
    def is_overdue(self) -> bool:
        """True si la tâche est en retard (due_at dépassée et non terminée)."""
        if not self.due_at or self.completed_at:
            return False
        return self.due_at < timezone.now()

    @property
    def is_started(self) -> bool:
        return self.started_at is not None

    def start(self) -> None:
        """Marque la tâche comme démarrée (idempotent)."""
        if self.started_at:
            return
        self.started_at = timezone.now()
        self.full_clean()
        self.save()

    def complete(self) -> None:
        """
        Marque la tâche comme terminée.

        À appeler depuis un service (`ProductionService.complete_task`), qui
        doit aussi faire transiter `status` vers le statut `is_final=True`.
        """
        if self.completed_at:
            return
        now = timezone.now()
        if not self.started_at:
            self.started_at = now
        self.completed_at = now
        self.full_clean()
        self.save()