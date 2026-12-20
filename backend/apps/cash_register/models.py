"""Caisse : CashRegister et CashSession (ouverture/clôture Z)."""

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import (
    MinValueValidator,
    RegexValidator,
)
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import BranchAwareModel, get_current_tenant_id


# FIX: format du code caisse (1-30 caractères alphanumériques, -, _).
CASH_REGISTER_CODE_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9\-_]{0,29}$",
    message=_(
        "Le code caisse doit comporter 1-30 caractères alphanumériques "
        "(A-Z, 0-9, -, _)."
    ),
)


# ---------------------------------------------------------------------------
# CashRegister
# ---------------------------------------------------------------------------
class CashRegister(BranchAwareModel):
    """Terminal de caisse physique ou Web POS dans une succursale."""

    name = models.CharField(max_length=80)
    # FIX: validation de format du code.
    code = models.CharField(
        max_length=30,
        validators=[CASH_REGISTER_CODE_VALIDATOR],
    )
    # FIX: hardware_id indexé (recherche fréquente en POS) + unique par caisse.
    hardware_id = models.CharField(max_length=100, blank=True, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "cash_register_register"
        verbose_name = _("Caisse")
        verbose_name_plural = _("Caisses")
        # FIX: ordre déterministe.
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["branch", "code"],
                name="unique_cash_register_per_branch",
            ),
            # FIX: hardware_id unique par tenant quand renseigné.
            models.UniqueConstraint(
                fields=["tenant", "hardware_id"],
                condition=~Q(hardware_id=""),
                name="unique_hardware_id_per_tenant",
            ),
        ]
        indexes = [
            # FIX: requête « caisses actives de la branche X ».
            models.Index(fields=["tenant", "branch", "is_active"]),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: code non vide.
        if not self.code or not str(self.code).strip():
            raise ValidationError(
                {"code": _("Le code caisse est obligatoire.")}
            )

        # FIX: name non vide.
        if not self.name or not str(self.name).strip():
            raise ValidationError(
                {"name": _("Le nom de la caisse est obligatoire.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du code (majuscules + trim).
        if self.code:
            self.code = self.code.upper().strip()
        if self.name:
            self.name = self.name.strip()

        # FIX: assigner tenant_id depuis le contexte AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        self.full_clean()
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# CashSession
# ---------------------------------------------------------------------------
class CashSession(BranchAwareModel):
    """Session d'ouverture et clôture Z d'une caisse (suivi au millime près)."""

    class Status(models.TextChoices):
        OPEN = "open", _("Ouverte")
        CLOSED = "closed", _("Fermée")

    cash_register = models.ForeignKey(
        CashRegister,
        on_delete=models.PROTECT,
        related_name="sessions",
    )
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="opened_cash_sessions",
    )
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="closed_cash_sessions",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )

    opening_balance = models.DecimalField(
        _("Fond de caisse initial (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    expected_closing_balance = models.DecimalField(
        _("Solde théorique clôture (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
    )
    # FIX: actual_closing_balance nullable — pas de borne négative imposée
    # (une caisse déficitaire est un signal, pas une erreur de validation).
    actual_closing_balance = models.DecimalField(
        _("Solde réel compté (TND)"),
        max_digits=12,
        decimal_places=3,
        null=True,
        blank=True,
    )
    # FIX: difference_amount nullable — calculé à la clôture.
    difference_amount = models.DecimalField(
        _("Écart de caisse (TND)"),
        max_digits=12,
        decimal_places=3,
        null=True,
        blank=True,
    )

    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    # FIX: notes borné.
    notes = models.TextField(blank=True, max_length=2000)

    class Meta:
        db_table = "cash_register_session"
        verbose_name = _("Session de caisse")
        verbose_name_plural = _("Sessions de caisse")
        # FIX: ordre déterministe.
        ordering = ["-opened_at"]
        constraints = [
            # FIX: une seule session OPEN par caisse à un instant t.
            # C'est LA faille critique de ce module : sans cette contrainte,
            # deux caissiers peuvent ouvrir deux sessions en parallèle sur
            # la même caisse → écarts incohérents en Z.
            models.UniqueConstraint(
                fields=["cash_register"],
                condition=Q(status="open"),
                name="unique_open_session_per_register",
            ),
            # FIX: une session CLOSED doit avoir closed_at + closed_by
            # + actual_closing_balance.
            models.CheckConstraint(
                check=(
                    Q(status="closed",
                      closed_at__isnull=False,
                      closed_by__isnull=False,
                      actual_closing_balance__isnull=False)
                    | ~Q(status="closed")
                ),
                name="closed_session_completeness",
            ),
            # FIX: une session OPEN ne doit pas avoir de champs de clôture.
            models.CheckConstraint(
                check=(
                    Q(status="open",
                      closed_at__isnull=True,
                      closed_by__isnull=True,
                      actual_closing_balance__isnull=True,
                      difference_amount__isnull=True)
                    | ~Q(status="open")
                ),
                name="open_session_has_no_closing_fields",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "cash_register", "status"]),
            # FIX: requête « sessions d'une caisse sur une période ».
            models.Index(fields=["tenant", "cash_register", "opened_at"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return (
            f"Session {self.cash_register.code} "
            f"[{self.status}] — {self.opened_at:%Y-%m-%d %H:%M}"
        )

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # --- 1. Cohérence cash_register ↔ branch + tenant ----------------
        if self.cash_register_id:
            try:
                register = self.cash_register
                register_branch_id = register.branch_id
                register_tenant_id = register.tenant_id
            except ObjectDoesNotExist:
                raise ValidationError(
                    {"cash_register": _("La caisse n'existe pas.")}
                )

            # FIX: la caisse doit appartenir à la même branche.
            if self.branch_id and register_branch_id != self.branch_id:
                raise ValidationError(
                    {
                        "cash_register": _(
                            "La caisse n'appartient pas à cette succursale."
                        )
                    }
                )

            # FIX: la caisse doit appartenir au même tenant.
            if self.tenant_id and register_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"cash_register": _("La caisse appartient à un autre tenant.")}
                )

        # --- 2. Cohérence opened_by / closed_by ↔ tenant ----------------
        for field_name, attr in (
            ("opened_by", "opened_by"),
            ("closed_by", "closed_by"),
        ):
            user_id = getattr(self, f"{attr}_id", None)
            if not user_id:
                continue
            # Les User ne sont pas tenant-scopés directement — on ne peut
            # pas vérifier le tenant ici sans requête supplémentaire.
            # NOTE: le service doit valider le rôle (EMPLOYEE du tenant).
            # Voir `CashSessionService.open_session()`.

        # --- 3. Status ↔ champs de clôture ------------------------------
        if self.status == self.Status.CLOSED:
            if not self.closed_at:
                raise ValidationError(
                    {"closed_at": _("Une session fermée doit avoir closed_at.")}
                )
            if not self.closed_by_id:
                raise ValidationError(
                    {"closed_by": _("Une session fermée doit avoir closed_by.")}
                )
            if self.actual_closing_balance is None:
                raise ValidationError(
                    {
                        "actual_closing_balance": _(
                            "Une session fermée doit avoir un solde réel."
                        )
                    }
                )
            if self.difference_amount is None:
                raise ValidationError(
                    {
                        "difference_amount": _(
                            "Une session fermée doit avoir un écart calculé."
                        )
                    }
                )

        if self.status == self.Status.OPEN:
            for f in (
                "closed_at",
                "closed_by_id",
                "actual_closing_balance",
                "difference_amount",
            ):
                if getattr(self, f) is not None:
                    raise ValidationError(
                        {
                            f: _(
                                "Une session ouverte ne doit pas avoir de "
                                "champ de clôture renseigné."
                            )
                        }
                    )

        # --- 4. Cohérence comptable de l'écart --------------------------
        # FIX: difference_amount = actual_closing_balance - expected_closing_balance
        if (
            self.actual_closing_balance is not None
            and self.expected_closing_balance is not None
            and self.difference_amount is not None
        ):
            expected_diff = (
                self.actual_closing_balance - self.expected_closing_balance
            )
            if expected_diff != self.difference_amount:
                raise ValidationError(
                    {
                        "difference_amount": _(
                            "Écart incohérent : attendu %(expected)s TND, "
                            "reçu %(actual)s TND."
                        )
                        % {
                            "expected": expected_diff,
                            "actual": self.difference_amount,
                        }
                    }
                )

        # --- 5. closed_at >= opened_at ---------------------------------
        if self.closed_at and self.opened_at and self.closed_at < self.opened_at:
            raise ValidationError(
                {
                    "closed_at": _(
                        "La date de clôture ne peut pas précéder la date "
                        "d'ouverture."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: assigner tenant_id depuis le contexte/caisse AVANT full_clean().
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()
        if self.tenant_id is None and self.cash_register_id:
            self.tenant_id = self.cash_register.tenant_id
        if self.tenant_id is None and self.branch_id:
            self.tenant_id = self.branch.tenant_id

        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    @property
    def is_open(self) -> bool:
        return self.status == self.Status.OPEN

    def compute_difference(self) -> Decimal:
        """Calcule l'écart réel - théorique."""
        if self.actual_closing_balance is None:
            return Decimal("0.000")
        return self.actual_closing_balance - self.expected_closing_balance

    def close(
        self,
        *,
        actual_closing_balance: Decimal,
        closed_by,
        notes: str = "",
    ) -> None:
        """
        FIX: clôture atomique d'une session.

        À appeler depuis un service (`CashSessionService.close_session`),
        jamais directement en vue.
        """
        if self.status == self.Status.CLOSED:
            raise ValidationError(_("Cette session est déjà fermée."))

        self.status = self.Status.CLOSED
        self.closed_at = timezone.now()
        self.closed_by = closed_by
        self.actual_closing_balance = actual_closing_balance
        self.difference_amount = (
            actual_closing_balance - self.expected_closing_balance
        )
        if notes:
            self.notes = (self.notes + "\n" + notes).strip()

        self.full_clean()
        self.save()