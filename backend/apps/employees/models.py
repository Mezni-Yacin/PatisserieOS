"""Profil RH des employés (Employee)."""

from decimal import Decimal

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import TenantAwareModel, get_current_tenant_id


# FIX: validation du format du matricule (1-30 caractères alphanumériques).
EMPLOYEE_CODE_VALIDATOR = RegexValidator(
    regex=r"^[A-Z0-9][A-Z0-9\-_]{0,29}$",
    message=_(
        "Le matricule doit comporter 1-30 caractères alphanumériques "
        "(A-Z, 0-9, -, _)."
    ),
)


class Employee(TenantAwareModel):
    """Profil RH d'un employé rattaché à une pâtisserie et optionnellement à une succursale."""

    class Status(models.TextChoices):
        ACTIVE = "active", _("Actif")
        ON_LEAVE = "on_leave", _("En congé")
        SUSPENDED = "suspended", _("Suspendu")
        TERMINATED = "terminated", _("Fin de contrat")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="employee_profiles",
    )
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="employees",
    )

    # FIX: validation de format du matricule.
    employee_code = models.CharField(
        _("Matricule"),
        max_length=30,
        validators=[EMPLOYEE_CODE_VALIDATOR],
    )
    job_title = models.CharField(_("Poste"), max_length=100)
    hire_date = models.DateField(null=True, blank=True)
    monthly_salary = models.DecimalField(
        _("Salaire mensuel (TND)"),
        max_digits=12,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
    )
    pos_pin_hash = models.CharField(
        _("PIN Caisse POS hashé"),
        max_length=128,
        blank=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    notes = models.TextField(blank=True, max_length=2000)

    class Meta:
        db_table = "employees_employee"
        verbose_name = _("Employé")
        verbose_name_plural = _("Employés")
        # FIX: ordre déterministe.
        ordering = ["employee_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "user"],
                name="unique_employee_user_per_tenant",
            ),
            models.UniqueConstraint(
                fields=["tenant", "employee_code"],
                name="unique_employee_code_per_tenant",
            ),
        ]
        indexes = [
            # FIX: index composite pour les requêtes RH fréquentes.
            models.Index(fields=["tenant", "status"]),
            models.Index(fields=["tenant", "branch", "status"]),
        ]

    def __str__(self) -> str:
        return f"{self.employee_code} - {self.user.full_name}"

    # -----------------------------------------------------------------------
    # Helpers PIN POS (hashage sécurisé)
    # -----------------------------------------------------------------------
    def set_pos_pin(self, raw_pin: str) -> None:
        """
        FIX: hashage sécurisé du PIN POS.

        Le PIN n'est jamais stocké en clair. Longueur attendue : 4 à 6 chiffres.
        """
        if not raw_pin or not raw_pin.isdigit() or not (4 <= len(raw_pin) <= 6):
            raise ValidationError(
                _("Le PIN POS doit être composé de 4 à 6 chiffres.")
            )
        self.pos_pin_hash = make_password(raw_pin)

    def check_pos_pin(self, raw_pin: str) -> bool:
        """FIX: vérification du PIN POS contre son hash."""
        if not self.pos_pin_hash or not raw_pin:
            return False
        return check_password(raw_pin, self.pos_pin_hash)

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def _get_branch_tenant_id(self):
        """
        FIX: récupère le tenant_id de la branche sans crasher si elle
        n'existe pas (ex: branche supprimée entre-temps).
        """
        try:
            return self.branch.tenant_id
        except ObjectDoesNotExist:
            raise ValidationError(
                {"branch": _("La succursale sélectionnée n'existe pas.")}
            )

    def clean(self):
        super().clean()

        # FIX: matricule non vide.
        if not self.employee_code or not str(self.employee_code).strip():
            raise ValidationError(
                {"employee_code": _("Le matricule est obligatoire.")}
            )

        # FIX: cohérence branche ↔ tenant, avec gestion du cas
        # « branche inexistante ».
        if self.branch_id and self.tenant_id:
            branch_tenant_id = self._get_branch_tenant_id()
            if branch_tenant_id != self.tenant_id:
                raise ValidationError(
                    {"branch": _("La succursale n'appartient pas à ce tenant.")}
                )

        # FIX: un employé terminé ne peut pas avoir de PIN POS actif.
        if self.status == self.Status.TERMINATED and self.pos_pin_hash:
            raise ValidationError(
                {
                    "pos_pin_hash": _(
                        "Un employé en fin de contrat ne doit plus avoir de "
                        "PIN POS actif."
                    )
                }
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du matricule (majuscules + trim) pour rendre
        # la contrainte UniqueConstraint insensible à la casse.
        if self.employee_code:
            self.employee_code = self.employee_code.upper().strip()

        # FIX: assigner tenant_id depuis le contexte AVANT full_clean(),
        # sinon `full_clean()` échoue sur `tenant cannot be null`.
        if self.tenant_id is None:
            self.tenant_id = get_current_tenant_id()

        # FIX: exécute clean() + validateurs de champ + validate_unique
        # + validate_constraints.
        self.full_clean()

        super().save(*args, **kwargs)