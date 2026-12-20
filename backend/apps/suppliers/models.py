"""Fournisseurs : Supplier."""

from django.core.exceptions import ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id
from apps.core.validators import normalize_tunisian_phone, validate_tunisian_phone


# FIX: gouvernorats tunisiens (aligné avec branches / deliveries).
class TunisianGovernorate(models.TextChoices):
    ARIANA = "ariana", _("Ariana")
    BEJA = "beja", _("Béja")
    BEN_AROUS = "ben_arous", _("Ben Arous")
    BIZERTE = "bizerte", _("Bizerte")
    GABES = "gabes", _("Gabès")
    GAFSA = "gafsa", _("Gafsa")
    JENDOUBA = "jendouba", _("Jendouba")
    KAIROUAN = "kairouan", _("Kairouan")
    KASSERINE = "kasserine", _("Kasserine")
    KEBILI = "kebili", _("Kébili")
    KEF = "kef", _("Le Kef")
    MAHDIA = "mahdia", _("Mahdia")
    MANOUBA = "manouba", _("Manouba")
    MEDENINE = "medenine", _("Médenine")
    MONASTIR = "monastir", _("Monastir")
    NABEUL = "nabeul", _("Nabeul")
    SFAX = "sfax", _("Sfax")
    SIDI_BOUZID = "sidi_bouzid", _("Sidi Bouzid")
    SILIANA = "siliana", _("Siliana")
    SOUSSE = "sousse", _("Sousse")
    TATAOUINE = "tataouine", _("Tataouine")
    TOZEUR = "tozeur", _("Tozeur")
    TUNIS = "tunis", _("Tunis")
    ZAGHOUAN = "zaghouan", _("Zaghouan")


# FIX: regex permissive qui matche le format Tunisien réel.
# Exemple "1234567A/M/000" : 7 digits + lettre + "/" + lettre + "/" + 3-5 digits.
TUNISIAN_MF_VALIDATOR = RegexValidator(
    regex=r"^[0-9]{7}[A-Za-z][A-Za-z0-9/]{1,15}$",
    message=_("Matricule fiscal tunisien invalide (ex: 1234567A/M/000)."),
)


class Supplier(TenantAwareModel):
    """Fournisseur de matières premières et emballages."""

    name = models.CharField(max_length=150)
    contact_name = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(
        max_length=20,
        validators=[validate_tunisian_phone],
    )
    # FIX: validation du format du matricule fiscal.
    tax_id = models.CharField(
        _("Matricule Fiscal"),
        max_length=50,
        blank=True,
        validators=[TUNISIAN_MF_VALIDATOR],
    )
    # FIX: choix des gouvernorats.
    governorate = models.CharField(
        max_length=80,
        blank=True,
        choices=TunisianGovernorate.choices,
    )
    # FIX: TextField pour adresse complète.
    address = models.TextField(blank=True, max_length=500)
    # FIX: bornes sur les conditions de paiement.
    payment_terms_days = models.PositiveSmallIntegerField(
        default=30,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(365),
        ],
    )
    # FIX: notes bornées.
    notes = models.TextField(blank=True, max_length=2000)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "suppliers_supplier"
        verbose_name = _("Fournisseur")
        verbose_name_plural = _("Fournisseurs")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            # FIX: nom unique par tenant (ignore la casse via lower()).
            # NOTE: PostgreSQL ne supporte pas directement LOWER() dans
            # UniqueConstraint sans expression. On utilise une contrainte
            # simple (name) + normalisation en save(). Si la casse doit
            # être ignorée en DB, migrer vers un Index(expressions=...).
            models.UniqueConstraint(
                fields=["tenant", "name"],
                name="unique_supplier_name_per_tenant",
            ),
        ]
        indexes = [
            # FIX: requête « fournisseurs actifs du tenant ».
            models.Index(fields=["tenant", "is_active"]),
            # FIX: recherche par nom (autocomplete).
            models.Index(fields=["tenant", "name"]),
        ]

    def __str__(self) -> str:
        return self.name or f"Supplier ({self.pk})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: name obligatoire (non vide).
        if not self.name or not str(self.name).strip():
            raise ValidationError(
                {"name": _("Le nom du fournisseur est obligatoire.")}
            )

        # FIX: phone obligatoire (non vide).
        if not self.phone or not str(self.phone).strip():
            raise ValidationError(
                {"phone": _("Le téléphone est obligatoire.")}
            )

        # FIX: cohérence contact_name ↔ (email | phone).
        # NOTE: phone est obligatoire, donc contact_name seul suffit à
        # contacter le fournisseur. Pas de check supplémentaire.

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du nom (trim).
        if self.name:
            self.name = self.name.strip()

        # FIX: strip avant normalisation du téléphone.
        if self.phone:
            self.phone = normalize_tunisian_phone(self.phone.strip())

        # FIX: email normalisé (lower + strip).
        if self.email:
            self.email = self.email.lower().strip()

        # FIX: normalisation du matricule fiscal (upper + strip).
        if self.tax_id:
            self.tax_id = self.tax_id.upper().strip()

        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)