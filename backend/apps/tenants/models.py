"""Modèle Tenant — pâtisserie/entreprise cliente abonnée à PatisserieOS."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel
from apps.core.validators import normalize_tunisian_phone, validate_tunisian_phone


# FIX: validateur de devise ISO 4217 (3 lettres majuscules).
CURRENCY_VALIDATOR = RegexValidator(
    regex=r"^[A-Z]{3}$",
    message=_("Code devise ISO 4217 attendu (3 lettres majuscules, ex: TND)."),
)


class Tenant(BaseModel):
    """
    Représente une pâtisserie/entreprise cliente abonnée à PatisserieOS.
    Chaque tenant dispose de son propre sous-domaine (<slug>.patisserieos.tn)
    et de ses données strictement isolées.
    """

    class Status(models.TextChoices):
        TRIAL = "trial", _("Essai gratuit")
        ACTIVE = "active", _("Actif")
        SUSPENDED = "suspended", _("Suspendu")
        CANCELLED = "cancelled", _("Résilié")

    class Language(models.TextChoices):
        FR = "fr", _("Français")
        AR = "ar", _("العربية")
        EN = "en", _("English")

    name = models.CharField(_("Nom commercial"), max_length=150)
    slug = models.SlugField(
        _("Sous-domaine"),
        max_length=80,
        unique=True,
        help_text=_("Identifiant unique utilisé pour <slug>.patisserieos.tn"),
    )
    custom_domain = models.CharField(
        _("Domaine personnalisé"),
        max_length=255,
        unique=True,
        null=True,
        blank=True,
    )

    # Informations légales & fiscales (Tunisie)
    legal_name = models.CharField(_("Raison sociale"), max_length=200, blank=True)
    tax_id = models.CharField(_("Matricule Fiscal (MF)"), max_length=50, blank=True)
    commercial_register = models.CharField(
        _("Registre RNE"), max_length=50, blank=True
    )

    # Coordonnées principales
    email = models.EmailField(_("Email professionnel"))
    phone = models.CharField(
        _("Téléphone"),
        max_length=20,
        validators=[validate_tunisian_phone],
    )

    # État SaaS
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.TRIAL,
        db_index=True,
    )
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    # Paramètres régionaux & fiscaux Tunisie
    # FIX: validateur ISO 4217 + normalisation uppercase dans save().
    default_currency = models.CharField(
        max_length=3,
        default="TND",
        validators=[CURRENCY_VALIDATOR],
    )
    default_language = models.CharField(
        max_length=5,
        choices=Language.choices,
        default=Language.FR,
    )
    supported_languages = models.JSONField(default=list)
    default_vat_rate = models.DecimalField(
        _("Taux de TVA par défaut (%)"),
        max_digits=5,
        decimal_places=2,
        default=Decimal("19.00"),
        validators=[
            MinValueValidator(Decimal("0.00")),
            # FIX: borne supérieure — un taux de TVA ne peut pas dépasser 100 %.
            MaxValueValidator(Decimal("100.00")),
        ],
    )
    fiscal_stamp_amount = models.DecimalField(
        _("Timbre fiscal (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("1.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    settings = models.JSONField(default=dict, blank=True)

    # FIX: héritage de BaseModel.Meta pour conserver `ordering = ["-created_at"]`.
    class Meta(BaseModel.Meta):
        db_table = "tenants_tenant"
        verbose_name = _("Tenant")
        verbose_name_plural = _("Tenants")
        indexes = [
            # FIX: `slug` est déjà indexé par `unique=True` — index retiré.
            models.Index(fields=["status", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.slug})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence status ↔ is_active -----------------------------
        # FIX: un tenant suspendu/résilié doit être inactif.
        if (
            self.status in {self.Status.SUSPENDED, self.Status.CANCELLED}
            and self.is_active
        ):
            raise ValidationError(
                {
                    "is_active": _(
                        "Un tenant suspendu ou résilié doit avoir is_active=False."
                    )
                }
            )

        # --- 2. Cohérence default_language ↔ supported_languages ---------
        # FIX: valide les codes, les doublons, et l'inclusion de la langue par défaut.
        if self.supported_languages is None:
            raise ValidationError(
                {"supported_languages": _("La liste des langues est obligatoire.")}
            )
        if not isinstance(self.supported_languages, list):
            raise ValidationError(
                {"supported_languages": _("Doit être une liste de codes langue.")}
            )

        valid_langs = {choice.value for choice in self.Language}
        invalid = set(self.supported_languages) - valid_langs
        if invalid:
            raise ValidationError(
                {
                    "supported_languages": _(
                        "Codes langue invalides : %(codes)s."
                    )
                    % {"codes": ", ".join(sorted(invalid))}
                }
            )
        if len(set(self.supported_languages)) != len(self.supported_languages):
            raise ValidationError(
                {"supported_languages": _("Les langues doivent être uniques.")}
            )
        if (
            self.default_language
            and self.default_language not in self.supported_languages
        ):
            raise ValidationError(
                {
                    "default_language": _(
                        "La langue par défaut doit être incluse dans "
                        "supported_languages."
                    )
                }
            )

        # --- 3. Format du domaine personnalisé ---------------------------
        # FIX: refuse protocole, chemin, port, espaces internes.
        if self.custom_domain:
            if (
                "://" in self.custom_domain
                or "/" in self.custom_domain
                or ":" in self.custom_domain
                or " " in self.custom_domain
            ):
                raise ValidationError(
                    {
                        "custom_domain": _(
                            "Indiquez un domaine sans protocole, chemin, port "
                            "ni espace (ex: patisserie.example.tn)."
                        )
                    }
                )

        # --- 4. Devise ---------------------------------------------------
        # FIX: le validateur RegexValidator est exécuté par full_clean(),
        # mais on garde un check explicite pour les appels directs à clean().
        if self.default_currency:
            if len(self.default_currency) != 3 or not self.default_currency.isalpha():
                raise ValidationError(
                    {"default_currency": _("Code devise ISO à 3 lettres.")}
                )
            if self.default_currency != self.default_currency.upper():
                raise ValidationError(
                    {"default_currency": _("Le code devise doit être en majuscules.")}
                )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisations préalables (idempotentes).
        if self.slug:
            self.slug = self.slug.lower().strip()

        # FIX: `""` → None pour éviter la collision UNIQUE MySQL/PostgreSQL.
        if self.custom_domain is not None:
            self.custom_domain = self.custom_domain.strip().lower()
            if self.custom_domain == "":
                self.custom_domain = None

        if self.phone:
            # FIX: strip avant normalisation.
            self.phone = normalize_tunisian_phone(self.phone.strip())

        if self.email:
            self.email = self.email.lower().strip()

        if self.default_currency:
            self.default_currency = self.default_currency.upper().strip()

        if not self.supported_languages:
            self.supported_languages = [
                self.Language.FR,
                self.Language.AR,
            ]

        # FIX: exécute clean() + validateurs de champ + validate_unique.
        # Coût acceptable pour un Tenant (faible volume d'écriture).
        self.full_clean()

        super().save(*args, **kwargs)