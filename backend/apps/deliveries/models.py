"""Livraisons : DeliveryAddress et Delivery."""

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
from apps.core.validators import normalize_tunisian_phone, validate_tunisian_phone


# FIX: gouvernorats tunisiens (aligné avec branches).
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


def _delivery_proof_path(instance: "Delivery", filename: str) -> str:
    """FIX: chemin d'upload isolé par tenant + livraison."""
    return f"deliveries/{instance.tenant_id}/{instance.pk}/proofs/{filename}"


# FIX: transitions autorisées (machine à états).
ALLOWED_DELIVERY_TRANSITIONS = {
    "pending": {"assigned", "failed"},
    "assigned": {"picked_up", "failed"},
    "picked_up": {"in_transit", "failed"},
    "in_transit": {"delivered", "failed"},
    "delivered": set(),
    "failed": {"pending"},  # retry possible
}


# ---------------------------------------------------------------------------
# DeliveryAddress
# ---------------------------------------------------------------------------
class DeliveryAddress(TenantAwareModel):
    """Adresse de livraison enregistrée pour un client (avec coordonnées GPS pour livreur)."""

    customer = models.ForeignKey(
        "customers.Customer",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="addresses",
    )
    label = models.CharField(max_length=60, blank=True)
    recipient_name = models.CharField(max_length=150)
    recipient_phone = models.CharField(
        max_length=20,
        validators=[validate_tunisian_phone],
    )
    # FIX: choix des gouvernorats.
    governorate = models.CharField(
        max_length=80,
        choices=TunisianGovernorate.choices,
    )
    city = models.CharField(max_length=100)
    address_line = models.CharField(max_length=255)
    postal_code = models.CharField(max_length=10, blank=True)

    # FIX: bornes géographiques.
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
    instructions = models.TextField(blank=True, max_length=2000)
    is_default = models.BooleanField(default=False)

    class Meta:
        db_table = "deliveries_address"
        verbose_name = _("Adresse de livraison")
        verbose_name_plural = _("Adresses de livraison")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            # FIX: une seule adresse par défaut par client.
            models.UniqueConstraint(
                fields=["tenant", "customer"],
                condition=Q(is_default=True, customer__isnull=False),
                name="unique_default_address_per_customer",
            ),
            # FIX: lat/lon appariées.
            models.CheckConstraint(
                check=(
                    Q(latitude__isnull=True, longitude__isnull=True)
                    | Q(latitude__isnull=False, longitude__isnull=False)
                ),
                name="address_coordinates_pair",
            ),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"{self.recipient_name} — {self.city} ({self.recipient_phone})"

    def clean(self):
        super().clean()

        # FIX: cohérence customer ↔ tenant.
        if self.customer_id and self.tenant_id:
            try:
                cust_tenant_id = self.customer.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"customer": _("Le client n'existe pas.")}
                )
            if cust_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"customer": _("Le client appartient à un autre tenant.")}
                )

        # FIX: coordonnées appariées.
        if (self.latitude is None) != (self.longitude is None):
            raise ValidationError(
                {
                    "latitude": _(
                        "Latitude et longitude doivent être renseignées ensemble."
                    )
                }
            )

        # FIX: champs obligatoires non vides.
        for field in ("recipient_name", "recipient_phone", "city", "address_line"):
            value = getattr(self, field)
            if not value or not str(value).strip():
                raise ValidationError(
                    {field: _("Ce champ est obligatoire.")}
                )

    def save(self, *args, **kwargs):
        # FIX: strip avant normalisation.
        if self.recipient_phone:
            self.recipient_phone = normalize_tunisian_phone(
                self.recipient_phone.strip()
            )

        # FIX: assigner tenant_id depuis le contexte/client AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.customer_id:
            self.tenant_id = self.customer.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# Delivery
# ---------------------------------------------------------------------------
class Delivery(BranchAwareModel):
    """Mission de livraison liée à une commande et suivie par un livreur."""

    class Status(models.TextChoices):
        PENDING = "pending", _("À assigner")
        ASSIGNED = "assigned", _("Assignée")
        PICKED_UP = "picked_up", _("Récupérée en boutique")
        IN_TRANSIT = "in_transit", _("En route")
        DELIVERED = "delivered", _("Livrée")
        FAILED = "failed", _("Échec livraison")

    order = models.OneToOneField(
        "orders.Order",
        on_delete=models.CASCADE,
        related_name="delivery",
    )
    delivery_zone = models.ForeignKey(
        "branches.DeliveryZone",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deliveries",
    )
    delivery_address = models.ForeignKey(
        DeliveryAddress,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="deliveries",
    )
        # FIX: `blank=True` — sinon full_clean() rejette `{}` et fait planter
    # la création API (le client n'envoie pas ce champ, c'est un snapshot
    # calculé côté service).
    address_snapshot = models.JSONField(default=dict, blank=True)

    driver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_deliveries",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    cod_amount_expected = models.DecimalField(
        _("Montant COD attendu (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    cod_amount_collected = models.DecimalField(
        _("Montant COD encaissé (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    cod_settled = models.BooleanField(default=False, help_text="Remis à la caisse")

    assigned_at = models.DateTimeField(null=True, blank=True)
    picked_up_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    # FIX: chemin d'upload isolé.
    proof_photo = models.ImageField(
        upload_to=_delivery_proof_path,
        null=True,
        blank=True,
    )
    failure_reason = models.TextField(blank=True, max_length=1000)

    class Meta:
        db_table = "deliveries_delivery"
        verbose_name = _("Livraison")
        verbose_name_plural = _("Livraisons")
        ordering = ["-created_at"]
        constraints = [
            # FIX: COD collecté <= COD attendu.
            models.CheckConstraint(
                check=Q(cod_amount_collected__lte=models.F("cod_amount_expected")),
                name="delivery_cod_collected_lte_expected",
            ),
            # FIX: une livraison LIVRÉE doit avoir delivered_at.
            models.CheckConstraint(
                check=(
                    Q(status="delivered", delivered_at__isnull=False)
                    | ~Q(status="delivered")
                ),
                name="delivery_delivered_has_delivered_at",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "driver", "status"]),
            # FIX: requêtes fréquentes.
            models.Index(fields=["tenant", "status", "created_at"]),
            models.Index(fields=["tenant", "branch", "status"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"Delivery #{self.order.order_number} [{self.status}]"

    def clean(self):
        super().clean()

        # --- 1. Cohérence order ↔ tenant --------------------------------
        if self.order_id and self.tenant_id:
            try:
                order_tenant_id = self.order.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"order": _("La commande n'existe pas.")}
                )
            if order_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"order": _("La commande appartient à un autre tenant.")}
                )

        # --- 2. Cohérence delivery_address ↔ tenant + order.customer ----
        if self.delivery_address_id:
            try:
                address = self.delivery_address
                address_tenant_id = address.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"delivery_address": _("L'adresse n'existe pas.")}
                )
            if self.tenant_id and address_tenant_id != self.tenant_id:
                raise ValidationError(
                    {
                        "delivery_address": _(
                            "L'adresse appartient à un autre tenant."
                        )
                    }
                )
            # FIX: cohérence avec le client de la commande (si adresse liée à un client).
            if self.order_id and address.customer_id:
                try:
                    order_customer_id = self.order.customer_id
                except ObjectDoesNotExist:
                    order_customer_id = None
                if order_customer_id and address.customer_id != order_customer_id:
                    raise ValidationError(
                        {
                            "delivery_address": _(
                                "L'adresse n'appartient pas au client de la commande."
                            )
                        }
                    )

        # --- 3. Cohérence delivery_zone ↔ branch -----------------------
        if self.delivery_zone_id and self.branch_id:
            try:
                zone_branch_id = self.delivery_zone.branch_id
            except ObjectDoesNotExist:
                zone_branch_id = None
            if zone_branch_id and zone_branch_id != self.branch_id:
                raise ValidationError(
                    {
                        "delivery_zone": _(
                            "La zone de livraison appartient à une autre branche."
                        )
                    }
                )

        # --- 4. Statut ↔ timestamps ------------------------------------
        if self.status == self.Status.ASSIGNED and not self.assigned_at:
            raise ValidationError(
                {"assigned_at": _("Une livraison assignée doit avoir assigned_at.")}
            )
        if self.status == self.Status.PICKED_UP and not self.picked_up_at:
            raise ValidationError(
                {"picked_up_at": _("Une livraison récupérée doit avoir picked_up_at.")}
            )
        if self.status == self.Status.DELIVERED and not self.delivered_at:
            raise ValidationError(
                {"delivered_at": _("Une livraison livrée doit avoir delivered_at.")}
            )
        if self.status == self.Status.FAILED and not self.failure_reason:
            raise ValidationError(
                {"failure_reason": _("Une livraison échouée doit avoir une raison.")}
            )

        # --- 5. COD -----------------------------------------------------
        if self.cod_amount_collected > self.cod_amount_expected:
            raise ValidationError(
                {
                    "cod_amount_collected": _(
                        "Le montant encaissé ne peut pas dépasser le montant "
                        "attendu."
                    )
                }
            )
        if self.cod_settled and self.cod_amount_collected == 0:
            raise ValidationError(
                {
                    "cod_settled": _(
                        "Impossible de marquer le COD comme remis sans "
                        "encaissement."
                    )
                }
            )
        if (
            self.status != self.Status.DELIVERED
            and self.cod_amount_collected > 0
            and not self.cod_settled
        ):
            # Warning implicite : on autorise la collecte avant status=delivered
            # (encaissement en route), mais on documente.
            pass

    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id avant full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.order_id:
            self.tenant_id = self.order.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Machine à états
    # -----------------------------------------------------------------------
    def can_transition_to(self, new_status: str) -> bool:
        """FIX: vérifie qu'une transition est autorisée."""
        return new_status in ALLOWED_DELIVERY_TRANSITIONS.get(self.status, set())

    def transition_to(
        self,
        new_status: str,
        *,
        driver=None,
        failure_reason: str = "",
    ) -> None:
        """
        FIX: transition atomique avec gestion automatique des timestamps.
        """
        if not self.can_transition_to(new_status):
            raise ValidationError(
                _("Transition de livraison invalide : %(current)s → %(new)s.")
                % {"current": self.status, "new": new_status}
            )

        self.status = new_status
        now = timezone.now()

        if new_status == self.Status.ASSIGNED:
            if driver is not None:
                self.driver = driver
            if not self.assigned_at:
                self.assigned_at = now
        elif new_status == self.Status.PICKED_UP and not self.picked_up_at:
            self.picked_up_at = now
        elif new_status == self.Status.DELIVERED and not self.delivered_at:
            self.delivered_at = now
        elif new_status == self.Status.FAILED:
            self.failure_reason = failure_reason or self.failure_reason

        self.full_clean()
        self.save()