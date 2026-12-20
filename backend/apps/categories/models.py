"""Catégories de produits hiérarchiques (Category)."""

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import models
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


def _category_image_path(instance: "Category", filename: str) -> str:
    """FIX: chemins d'upload isolés par tenant pour éviter les collisions."""
    return f"categories/{instance.tenant_id}/{filename}"


class Category(TenantAwareModel):
    """Catégorie de produits hiérarchique (ex: Gâteaux d'anniversaire, Pâtisserie Tunisienne)."""

    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="children",
    )
    name = models.JSONField(default=dict)
    # FIX: slug unique par tenant, validation de format via SlugField.
    # (SlugField impose déjà `[-a-zA-Z0-9_]+`, mais on normalise en save()).
    slug = models.SlugField(max_length=100)
    description = models.JSONField(default=dict, blank=True)
    # FIX: upload isolé par tenant.
    image = models.ImageField(
        upload_to=_category_image_path,
        null=True,
        blank=True,
    )
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "categories_category"
        verbose_name = _("Catégorie")
        verbose_name_plural = _("Catégories")
        ordering = ["sort_order", "created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "slug"],
                name="unique_category_slug_per_tenant",
            ),
           # ✅ FIX : `pk` n'est pas un vrai nom de champ → utiliser `id`
            models.CheckConstraint(
                check=~models.Q(id=models.F("parent_id")),
                name="category_not_self_parent",
            ),
        ]
        indexes = [
            # FIX: index composite pour les requêtes fréquentes.
            models.Index(fields=["tenant", "parent", "is_active"]),
            models.Index(fields=["tenant", "is_active"]),
        ]

    def __str__(self) -> str:
        # FIX: guard None + fallback robuste sur slug.
        if isinstance(self.name, dict):
            label = (
                self.name.get("fr")
                or self.name.get("ar")
                or self.name.get("en")
            )
        else:
            label = str(self.name) if self.name else None
        return label or self.slug or f"Category ({self.pk})"

    # -----------------------------------------------------------------------
    # Helpers hiérarchiques
    # -----------------------------------------------------------------------
    def _get_ancestors_ids(self) -> set:
        """
        FIX: retourne l'ensemble des IDs ancêtres (incluant le parent direct)
        pour détecter les cycles (A→B→C→A).

        Remonte la chaîne parent tant que possible, avec un garde-fou de
        profondeur pour éviter une boucle infinie si les données sont déjà
        corrompues en base.
        """
        ancestors = set()
        node = self.parent
        max_depth = 100  # garde-fou anti-boucle infinie sur données corrompues
        depth = 0
        while node is not None and depth < max_depth:
            if node.pk in ancestors:
                # Cycle déjà présent dans les données historiques.
                break
            ancestors.add(node.pk)
            node = node.parent
            depth += 1
        return ancestors

    def clean(self):
        super().clean()

        # --- 1. `name` doit contenir au moins une langue ----------------
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom de la catégorie doit contenir au moins une langue.")}
            )

        # --- 2. Auto-référence directe ----------------------------------
        if self.parent_id and self.parent_id == self.pk:
            raise ValidationError(
                {"parent": _("Une catégorie ne peut pas être son propre parent.")}
            )

        # --- 3. Cohérence tenant + cycle --------------------------------
        if self.parent_id:
            try:
                parent_tenant_id = self.parent.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"parent": _("La catégorie parente n'existe pas.")}
                )

            if self.tenant_id and parent_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"parent": _("La catégorie parente appartient à un autre tenant.")}
                )

            # FIX: détection de cycle sur toute la chaîne d'ancêtres.
            if self.pk and self.pk in self._get_ancestors_ids():
                raise ValidationError(
                    {"parent": _("Impossible : cette catégorie serait son propre ancêtre (cycle).")}
                )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du slug (lower + slugify) pour garantir
        # un format valide même en saisie directe.
        if self.slug:
            self.slug = slugify(self.slug.lower().strip())
        elif self.name:
            # FIX: génération automatique depuis la première langue disponible.
            for lang in ("fr", "ar", "en"):
                if isinstance(self.name, dict) and self.name.get(lang):
                    self.slug = slugify(self.name[lang])
                    break

        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        # FIX: exécute clean() + validateurs + validate_unique + validate_constraints.
        self.full_clean()

        super().save(*args, **kwargs)