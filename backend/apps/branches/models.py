"""Succursales (Branch) et zones de livraison (DeliveryZone)."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import (
    BranchAwareModel,
    TenantAwareModel,
    get_current_tenant_id,
)
from apps.core.validators import normalize_tunisian_phone, validate_tunisian_phone


# ---------------------------------------------------------------------------
# Constantes partagées
# ---------------------------------------------------------------------------
class TunisianGovernorate(models.TextChoices):
    """Les 24 gouvernorats tunisiens (source : INS)."""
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


BRANCH_CODE_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9\-_]{0,19}$",
    message=_("Le code doit comporter 1-20 caractères alphanumériques (A-Z, 0-9, -, _)."),
)


# ---------------------------------------------------------------------------
# Branch
# ---------------------------------------------------------------------------
class Branch(TenantAwareModel):
    """Succursale / point de vente physique d'une pâtisserie."""

    name = models.JSONField(
        default=dict,
        help_text='{"fr": "Lac 2", "ar": "البحيرة 2"}',
    )
    # FIX: validation de format du code.
    code = models.CharField(
        max_length=20,
        validators=[BRANCH_CODE_VALIDATOR],
    )

    # FIX: index sur phone pour les recherches.
    phone = models.CharField(
        max_length=20,
        db_index=True,
        validators=[validate_tunisian_phone],
    )
    whatsapp_number = models.CharField(
        max_length=20,
        blank=True,
        validators=[validate_tunisian_phone],
    )
    email = models.EmailField(blank=True)

    # Localisation Tunisie
    # FIX: `choices` basées sur les 24 gouvernorats officiels.
    governorate = models.CharField(
        _("Gouvernorat"),
        max_length=80,
        choices=TunisianGovernorate.choices,
        db_index=True,
    )
    city = models.CharField(_("Ville / Délégation"), max_length=100)
    address_line = models.CharField(_("Adresse"), max_length=255)
    postal_code = models.CharField(_("Code postal"), max_length=10, blank=True)

    # FIX: bornes géographiques correctes (latitude ∈ [-90, 90],
    # longitude ∈ [-180, 180]).
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("-90.000000")),
            MaxValueValidator(Decimal("90.000000")),
        ],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal("-180.000000")),
            MaxValueValidator(Decimal("180.000000")),
        ],
    )

    opening_hours = models.JSONField(default=dict, blank=True)

    is_main = models.BooleanField(default=False)
    supports_pickup = models.BooleanField(default=True)
    supports_delivery = models.BooleanField(default=True)
    supports_pos = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "branches_branch"
        verbose_name = _("Succursale")
        verbose_name_plural = _("Succursales")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "code"],
                name="unique_branch_code_per_tenant",
            ),
            # FIX: une seule branche principale par tenant.
            models.UniqueConstraint(
                fields=["tenant"],
                condition=Q(is_main=True),
                name="unique_main_branch_per_tenant",
            ),
            # FIX: lat/lon doivent être soit toutes deux NULL, soit toutes deux renseignées.
            models.CheckConstraint(
                check=(
                    Q(latitude__isnull=True, longitude__isnull=True)
                    | Q(latitude__isnull=False, longitude__isnull=False)
                ),
                name="branch_coordinates_pair",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "is_active"]),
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
        return f"{label or self.code} [{self.tenant_id}]"

    # -----------------------------------------------------------------------
    # Validation
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: au moins une langue dans `name`.
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom de la succursale doit contenir au moins une langue.")}
            )

        # FIX: une branche principale doit être active.
        if self.is_main and not self.is_active:
            raise ValidationError(
                {"is_active": _("Une succursale principale doit être active.")}
            )

        # FIX: coordonnées appariées (redondant avec CheckConstraint, mais
        # message d'erreur plus clair en admin/form).
        if (self.latitude is None) != (self.longitude is None):
            raise ValidationError(
                {
                    "latitude": _(
                        "Latitude et longitude doivent être renseignées ensemble."
                    )
                }
            )

        # FIX: `opening_hours` doit être un dict (structure libre mais typée).
        if self.opening_hours is not None and not isinstance(self.opening_hours, dict):
            raise ValidationError(
                {"opening_hours": _("Les horaires doivent être un objet JSON.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisations (idempotentes).
        if self.code:
            self.code = self.code.upper().strip()
        if self.phone:
            self.phone = normalize_tunisian_phone(self.phone.strip())
        if self.whatsapp_number:
            self.whatsapp_number = normalize_tunisian_phone(
                self.whatsapp_number.strip()
            )
        if self.email:
            self.email = self.email.lower().strip()

        # FIX: assigner tenant_id avant full_clean() (sinon échec de
        # validation avant que TenantAwareModel.save() ne l'assigne).
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        # FIX: exécute clean() + validateurs + validate_unique + validate_constraints.
        self.full_clean()

        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# DeliveryZone
# ---------------------------------------------------------------------------
class DeliveryZone(BranchAwareModel):
    """Zone de livraison desservie par une succursale (tarification en TND)."""

    name = models.JSONField(
        default=dict,
        help_text='{"fr": "...", "ar": "...", "en": "..."}',
    )
    # FIX: `choices` basées sur les 24 gouvernorats officiels.
    governorate = models.CharField(
        _("Gouvernorat"),
        max_length=80,
        choices=TunisianGovernorate.choices,
        db_index=True,
    )
    delivery_fee = models.DecimalField(
        _("Frais de livraison (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    free_delivery_threshold = models.DecimalField(
        _("Seuil livraison gratuite (TND)"),
        max_digits=12,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    min_order_amount = models.DecimalField(
        _("Montant minimum de commande (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    estimated_minutes = models.PositiveIntegerField(
        default=45,
        # FIX: rejette 0 (livraison instantanée irréaliste).
        validators=[MinValueValidator(1)],
    )
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "branches_delivery_zone"
        verbose_name = _("Zone de livraison")
        verbose_name_plural = _("Zones de livraison")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            # FIX: cohérence seuil de gratuité vs frais.
            models.CheckConstraint(
                check=(
                    Q(free_delivery_threshold__isnull=True)
                    | Q(free_delivery_threshold__gte=models.F("delivery_fee"))
                ),
                name="delivery_zone_free_threshold_gte_fee",
            ),
            # FIX: cohérence min_order vs seuil de gratuité.
            models.CheckConstraint(
                check=(
                    Q(free_delivery_threshold__isnull=True)
                    | Q(min_order_amount__lte=models.F("free_delivery_threshold"))
                ),
                name="delivery_zone_min_order_lte_free_threshold",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "branch", "is_active"]),
            # FIX: index pour la requête « quelles zones livrent à X ? ».
            models.Index(fields=["tenant", "governorate", "is_active"]),
        ]

    def __str__(self) -> str:
        # FIX: guard None.
        if isinstance(self.name, dict):
            label = (
                self.name.get("fr")
                or self.name.get("ar")
                or self.name.get("en")
            )
        else:
            label = str(self.name) if self.name else None
        return f"{label or 'Zone'} ({self.delivery_fee} TND)"

    # -----------------------------------------------------------------------
    # Validation
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: au moins une langue dans `name`.
        if not isinstance(self.name, dict) or not self.name:
            raise ValidationError(
                {"name": _("Le nom de la zone doit contenir au moins une langue.")}
            )

        # FIX: seuil de gratuité >= frais de livraison.
        if (
            self.free_delivery_threshold is not None
            and self.free_delivery_threshold < self.delivery_fee
        ):
            raise ValidationError(
                {
                    "free_delivery_threshold": _(
                        "Le seuil de livraison gratuite doit être supérieur "
                        "ou égal aux frais de livraison."
                    )
                }
            )

        # FIX: montant minimum <= seuil de gratuité (sinon contradictoire).
        if (
            self.free_delivery_threshold is not None
            and self.min_order_amount > self.free_delivery_threshold
        ):
            raise ValidationError(
                {
                    "min_order_amount": _(
                        "Le montant minimum de commande ne peut pas dépasser "
                        "le seuil de livraison gratuite."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id avant full_clean() (cohérent avec
        # TenantAwareModel.save() qui l'assigne aussi, mais ici on en a
        # besoin AVANT full_clean()).
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        # FIX: exécute clean() + validateurs + validate_unique + validate_constraints.
        self.full_clean()

        # BranchAwareModel.save() vérifie la cohérence branche↔tenant
        # et l'assignation implicite, puis TenantAwareModel.save() fait
        # le reste.
        super().save(*args, **kwargs)