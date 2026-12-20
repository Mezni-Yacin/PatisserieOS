"""Boutique (Store) — identité visuelle et paramètres commerciaux d'un Tenant."""

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id
from apps.core.validators import normalize_tunisian_phone, validate_tunisian_phone


# FIX: validateur de couleur hexadécimale #RRGGBB.
HEX_COLOR_VALIDATOR = RegexValidator(
    regex=r"^#[0-9A-Fa-f]{6}$",
    message=_("Couleur hexadécimale attendue au format #RRGGBB."),
)


def _store_logo_path(instance: "Store", filename: str) -> str:
    """Chemin d'upload isolé par tenant pour éviter les collisions."""
    return f"stores/{instance.tenant_id}/logos/{filename}"


def _store_cover_path(instance: "Store", filename: str) -> str:
    """Chemin d'upload isolé par tenant pour éviter les collisions."""
    return f"stores/{instance.tenant_id}/covers/{filename}"


class Store(TenantAwareModel):
    """
    Identité visuelle, vitrine e-commerce et paramètres commerciaux
    d'une pâtisserie (1 Store par Tenant).
    """

    name = models.JSONField(
        default=dict,
        help_text='{"fr": "...", "ar": "...", "en": "..."}',
    )
    tagline = models.JSONField(default=dict, blank=True)
    description = models.JSONField(default=dict, blank=True)

    # FIX: upload isolé par tenant pour éviter les collisions de noms.
    logo = models.ImageField(
        upload_to=_store_logo_path,
        null=True,
        blank=True,
    )
    cover_image = models.ImageField(
        upload_to=_store_cover_path,
        null=True,
        blank=True,
    )

    # FIX: validation du format hexadécimal.
    primary_color = models.CharField(
        max_length=7,
        default="#8B4513",
        validators=[HEX_COLOR_VALIDATOR],
    )
    secondary_color = models.CharField(
        max_length=7,
        default="#F5E6D3",
        validators=[HEX_COLOR_VALIDATOR],
    )

    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(
        max_length=20,
        blank=True,
        validators=[validate_tunisian_phone],
    )
    whatsapp_number = models.CharField(
        _("Numéro WhatsApp"),
        max_length=20,
        blank=True,
        validators=[validate_tunisian_phone],
    )

    # FIX: max_length=500 pour les URLs longues (UTM, etc.).
    facebook_url = models.URLField(blank=True, max_length=500)
    instagram_url = models.URLField(blank=True, max_length=500)

    accepts_online_orders = models.BooleanField(default=True)
    accepts_custom_cakes = models.BooleanField(default=True)
    min_custom_cake_lead_hours = models.PositiveIntegerField(
        _("Délai minimum commande personnalisée (heures)"),
        default=48,
    )
    is_published = models.BooleanField(default=False, db_index=True)

    class Meta:
        db_table = "stores_store"
        verbose_name = _("Boutique")
        verbose_name_plural = _("Boutiques")
        # FIX: ordre déterministe (perdu sinon car Meta non héritée).
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant"],
                name="unique_store_per_tenant",
            ),
        ]

    def __str__(self) -> str:
        # FIX: guard None + fallback multi-langue.
        if isinstance(self.name, dict):
            label = (
                self.name.get("fr")
                or self.name.get("ar")
                or self.name.get("en")
            )
        else:
            label = str(self.name) if self.name else None
        return label or f"Store ({self.tenant_id})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: au moins une langue dans `name`.
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {
                    "name": _(
                        "Le nom de la boutique doit contenir au moins une langue."
                    )
                }
            )

        # FIX: cohérence acceptation commandes personnalisées ↔ délai.
        if self.accepts_custom_cakes and (
            self.min_custom_cake_lead_hours is None
            or self.min_custom_cake_lead_hours < 1
        ):
            raise ValidationError(
                {
                    "min_custom_cake_lead_hours": _(
                        "Le délai doit être au moins 1 heure si les commandes "
                        "personnalisées sont acceptées."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: strip avant normalisation.
        if self.contact_phone:
            self.contact_phone = normalize_tunisian_phone(
                self.contact_phone.strip()
            )
        if self.whatsapp_number:
            self.whatsapp_number = normalize_tunisian_phone(
                self.whatsapp_number.strip()
            )

        # FIX: normalisation email.
        if self.contact_email:
            self.contact_email = self.contact_email.lower().strip()

        # FIX: normalisation des couleurs (majuscules).
        if self.primary_color:
            self.primary_color = self.primary_color.upper().strip()
        if self.secondary_color:
            self.secondary_color = self.secondary_color.upper().strip()

        # FIX: `full_clean()` exige un `tenant_id` non NULL. On l'assigne
        # depuis le contexte AVANT la validation, sinon `full_clean()` lève
        # "tenant cannot be null" avant même que `TenantAwareModel.save()`
        # ne puisse le faire.
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        # FIX: exécute clean() + validateurs de champ + validate_unique
        # + validate_constraints.
        self.full_clean()

        super().save(*args, **kwargs)