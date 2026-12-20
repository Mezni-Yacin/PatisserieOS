"""Fiche client (Customer) isolée par tenant."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id
from apps.core.validators import normalize_tunisian_phone, validate_tunisian_phone


# FIX: validation basique du format du matricule fiscal tunisien.
# Format habituel : 7 chiffres + 1 lettre + 1 lettre + 3 chiffres + 000
# (tolérant : on accepte aussi les formats courts pour saisie POS rapide).
TUNISIAN_MF_VALIDATOR = RegexValidator(
    regex=r"^[0-9]{7}[A-Za-z][A-Za-z0-9/]{1,15}$",
    message=_(
        "Matricule fiscal tunisien invalide "
        "(ex: 1234567A/M/000)."
    ),
)


class Customer(TenantAwareModel):
    """Fiche client isolée par pâtisserie (peut être liée à un User ou créée en caisse POS)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="customer_profiles",
    )
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80, blank=True)
    email = models.EmailField(blank=True)
    # FIX: phone obligatoire, validé, normalisé, unique par tenant.
    phone = models.CharField(
        max_length=20,
        validators=[validate_tunisian_phone],
    )
    birth_date = models.DateField(null=True, blank=True)
    # FIX: validation du format du matricule fiscal pour clients B2B.
    tax_id = models.CharField(
        _("Matricule Fiscal (client B2B)"),
        max_length=50,
        blank=True,
        validators=[TUNISIAN_MF_VALIDATOR],
    )

    # NOTE: `orders_count` et `total_spent` sont des champs de cache
    # dénormalisés. Ils doivent être mis à jour via les services
    # (`recompute_stats()`) et jamais à la main.
    orders_count = models.PositiveIntegerField(default=0)
    total_spent = models.DecimalField(
        _("Total dépensé (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    accepts_marketing = models.BooleanField(default=True)
    notes = models.TextField(blank=True, max_length=2000)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "customers_customer"
        verbose_name = _("Client")
        verbose_name_plural = _("Clients")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "phone"],
                name="unique_customer_phone_per_tenant",
            ),
            # FIX: email unique par tenant quand renseigné (évite les doublons
            # de newsletter / fusion de compte ambiguë).
            models.UniqueConstraint(
                fields=["tenant", "email"],
                condition=Q(email__isnull=False) & ~Q(email=""),
                name="unique_customer_email_per_tenant",
            ),
            # FIX: un seul profil client par user et par tenant (optionnel
            # mais probablement voulu — retirer si un user doit pouvoir avoir
            # plusieurs fiches).
            models.UniqueConstraint(
                fields=["tenant", "user"],
                condition=Q(user__isnull=False),
                name="unique_customer_user_per_tenant",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "email"]),
            # FIX: index pour les recherches par nom (autocomplete POS).
            models.Index(fields=["tenant", "last_name", "first_name"]),
            models.Index(fields=["tenant", "is_active"]),
        ]

    def __str__(self) -> str:
        # FIX: fallback robuste quand first_name est vide.
        name = f"{self.first_name} {self.last_name}".strip()
        return f"{name or 'Client'} ({self.phone})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: prénom obligatoire (non vide).
        if not self.first_name or not self.first_name.strip():
            raise ValidationError(
                {"first_name": _("Le prénom est obligatoire.")}
            )

        # FIX: phone obligatoire et non vide.
        if not self.phone or not str(self.phone).strip():
            raise ValidationError(
                {"phone": _("Le téléphone est obligatoire.")}
            )

        # FIX: date de naissance non future.
        if self.birth_date and self.birth_date > timezone.localdate():
            raise ValidationError(
                {"birth_date": _("La date de naissance ne peut pas être future.")}
            )

        # FIX: cohérence compteurs (non négatifs — déjà couvert par le
        # validateur, mais on garde un check explicite pour la robustesse).
        if self.orders_count is not None and self.orders_count < 0:
            raise ValidationError(
                {"orders_count": _("Le nombre de commandes ne peut pas être négatif.")}
            )
        if self.total_spent is not None and self.total_spent < 0:
            raise ValidationError(
                {"total_spent": _("Le total dépensé ne peut pas être négatif.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisations (idempotentes).
        if self.first_name:
            self.first_name = self.first_name.strip()
        if self.last_name:
            self.last_name = self.last_name.strip()

        # FIX: strip avant normalisation du téléphone.
        if self.phone:
            self.phone = normalize_tunisian_phone(self.phone.strip())

        # FIX: email déjà normalisé (lower + strip).
        if self.email:
            self.email = self.email.lower().strip()

        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        # FIX: exécute clean() + validateurs de champ + validate_unique
        # + validate_constraints.
        self.full_clean()

        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier (dénormalisation contrôlée)
    # -----------------------------------------------------------------------
    def recompute_stats(self, *, save: bool = True) -> None:
        """
        FIX: recalcule `orders_count` et `total_spent` depuis les commandes
        réelles — source de vérité.

        À appeler depuis un signal `post_save`/`post_delete` sur `Order`,
        ou depuis une tâche de réconciliation périodique.
        """
        # Import local pour éviter une dépendance circulaire.
        from apps.orders.models import Order  # adapt if needed

        aggregates = Order.objects.filter(
            tenant_id=self.tenant_id,
            customer_id=self.pk,
            status__in=("paid", "delivered", "completed"),
        ).aggregate(
            count=models.Count("id"),
            total=models.Sum("total_amount", default=Decimal("0.000")),
        )
        self.orders_count = aggregates["count"] or 0
        self.total_spent = aggregates["total"] or Decimal("0.000")
        if save:
            # Écriture minimale (update_fields) pour éviter full_clean
            # et préserver les autres champs.
            type(self).unscoped_objects.filter(pk=self.pk).update(
                orders_count=self.orders_count,
                total_spent=self.total_spent,
            )