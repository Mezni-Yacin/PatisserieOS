"""Modèle utilisateur central de PatisserieOS."""

from typing import Optional

from django.contrib.auth.models import (
    AbstractBaseUser,
    BaseUserManager,
    PermissionsMixin,
)
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel
from apps.core.validators import normalize_tunisian_phone, validate_tunisian_phone


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _user_avatar_path(instance: "User", filename: str) -> str:
    """
    Chemin d'upload isolé par utilisateur pour éviter les collisions.
    Ex: users/avatars/<uuid>/<filename>
    """
    return f"users/avatars/{instance.pk}/{filename}"


# ---------------------------------------------------------------------------
# Manager
# ---------------------------------------------------------------------------
class UserManager(BaseUserManager):
    """Manager personnalisé utilisant l'email comme identifiant principal."""

    def create_user(
        self,
        email: str,
        password: Optional[str] = None,
        **extra_fields,
    ):
        if not email:
            raise ValueError(_("L'adresse email est obligatoire."))
        email = self.normalize_email(email).lower().strip()
        user = self.model(email=email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        email: str,
        password: Optional[str] = None,
        **extra_fields,
    ):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_platform_admin", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("is_verified", True)

        # FIX: validation des trois flags critiques (y compris platform_admin)
        # pour empêcher la création d'un superuser incohérent.
        if extra_fields.get("is_staff") is not True:
            raise ValueError(_("Un superutilisateur doit avoir is_staff=True."))
        if extra_fields.get("is_superuser") is not True:
            raise ValueError(_("Un superutilisateur doit avoir is_superuser=True."))
        if extra_fields.get("is_platform_admin") is not True:
            raise ValueError(
                _("Un superutilisateur doit avoir is_platform_admin=True.")
            )

        return self.create_user(email, password, **extra_fields)


# ---------------------------------------------------------------------------
# Modèle
# ---------------------------------------------------------------------------
class User(AbstractBaseUser, PermissionsMixin, BaseModel):
    """
    Utilisateur central de PatisserieOS.
    Les accès par pâtisserie/succursale et les 9 rôles métier sont gérés
    via UserRole dans l'application `permissions`.
    """

    class Language(models.TextChoices):
        FR = "fr", _("Français")
        AR = "ar", _("العربية")
        EN = "en", _("English")

    # FIX: unique=True crée déjà un index → db_index redondant retiré.
    email = models.EmailField(_("Email"), unique=True)

    phone = models.CharField(
        _("Téléphone"),
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        validators=[validate_tunisian_phone],
    )
    first_name = models.CharField(_("Prénom"), max_length=80)
    last_name = models.CharField(_("Nom"), max_length=80)

    preferred_language = models.CharField(
        max_length=5,
        choices=Language.choices,
        default=Language.FR,
    )

    # FIX: upload isolé par utilisateur pour éviter les collisions de noms.
    avatar = models.ImageField(
        upload_to=_user_avatar_path,
        null=True,
        blank=True,
    )

    is_active = models.BooleanField(default=True, db_index=True)
    is_staff = models.BooleanField(default=False)
    is_platform_admin = models.BooleanField(
        _("Super Admin SaaS"),
        default=False,
        db_index=True,
    )
    is_verified = models.BooleanField(default=False)
    last_login_ip = models.GenericIPAddressField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    # FIX: hérite de BaseModel.Meta pour conserver `ordering = ["-created_at"]`
    # (perdu sinon car Django n'hérite pas automatiquement des Meta parents).
    class Meta(BaseModel.Meta):
        db_table = "accounts_user"
        verbose_name = _("Utilisateur")
        verbose_name_plural = _("Utilisateurs")

    def __str__(self) -> str:
        return f"{self.full_name} <{self.email}>"

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def clean(self):
        super().clean()

        # FIX: cohérence des flags d'administration.
        if self.is_platform_admin and not self.is_staff:
            raise ValidationError(
                _("Un administrateur plateforme doit avoir is_staff=True.")
            )
        if self.is_superuser and not self.is_platform_admin:
            raise ValidationError(
                _("Un superutilisateur doit aussi être is_platform_admin=True.")
            )

        # FIX: validation du téléphone AVANT normalisation.
        if self.phone:
            validate_tunisian_phone(self.phone)
def save(self, *args, **kwargs):
    # Normalisation email
    if self.email:
        self.email = self.email.lower().strip()

    # Normalisation téléphone
    if isinstance(self.phone, str):
        self.phone = self.phone.strip()

    if self.phone == "":
        self.phone = None
    elif self.phone:
        self.phone = normalize_tunisian_phone(self.phone)

    # FIX: full_clean() gère nativement les champs blank=True vides
    # (skip des validateurs) — l'ancienne boucle manuelle levait une erreur
    # sur phone=None pour les superusers plateforme.
    self.full_clean()

    super().save(*args, **kwargs)