"""Modèles abstraits socles et gestionnaires d'isolation multi-tenant."""

import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Optional
from uuid import UUID

from django.core.exceptions import (
    ObjectDoesNotExist,
    PermissionDenied,
    ValidationError,
)
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


# ---------------------------------------------------------------------------
# Contexte Tenant (thread-safe & async-safe)
# ---------------------------------------------------------------------------
_current_tenant_id: ContextVar[Optional[UUID]] = ContextVar(
    "current_tenant_id", default=None
)
_bypass_tenant_isolation: ContextVar[bool] = ContextVar(
    "bypass_tenant_isolation", default=False
)


def get_current_tenant_id() -> Optional[UUID]:
    return _current_tenant_id.get()


def set_current_tenant_id(tenant_id: Optional[UUID]):
    return _current_tenant_id.set(tenant_id)


def reset_current_tenant_id(token) -> None:
    _current_tenant_id.reset(token)


def is_tenant_bypassed() -> bool:
    return _bypass_tenant_isolation.get()


@contextmanager
def tenant_context(tenant_id: Optional[UUID]):
    token = _current_tenant_id.set(tenant_id)
    try:
        yield
    finally:
        _current_tenant_id.reset(token)


@contextmanager
def unsafe_unscoped_context():
    """
    Bypass explicite de l'isolation tenant.

    À n'utiliser que pour :
    - les migrations / scripts de maintenance,
    - les tâches d'administration cross-tenant,
    - les tests d'intégration.

    Toute requête exécutée dans ce contexte voit TOUS les tenants.
    """
    token = _bypass_tenant_isolation.set(True)
    try:
        yield
    finally:
        _bypass_tenant_isolation.reset(token)


class TenantIsolationError(PermissionDenied):
    """Levée lorsqu'une opération tente de violer l'isolation multi-tenant."""


# ---------------------------------------------------------------------------
# Modèles abstraits
# ---------------------------------------------------------------------------
class UUIDModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SoftDeleteModel(models.Model):
    is_deleted = models.BooleanField(default=False, db_index=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True

    def soft_delete(self) -> None:
        if self.is_deleted:
            return
        self.is_deleted = True
        self.deleted_at = timezone.now()

        # FIX: `updated_at` n'est présent que si le modèle concret hérite
        # aussi de TimeStampedModel. On ne l'ajoute aux update_fields que
        # s'il existe réellement, pour éviter un FieldDoesNotExist.
        concrete_field_names = {f.name for f in self._meta.concrete_fields}
        update_fields = ["is_deleted", "deleted_at"]
        if "updated_at" in concrete_field_names:
            update_fields.append("updated_at")

        self.save(update_fields=update_fields)


class BaseModel(UUIDModel, TimeStampedModel):
    """Modèle de base pour toutes les entités de la plateforme."""

    class Meta:
        abstract = True
        ordering = ["-created_at"]


class TenantQuerySet(models.QuerySet):
    def for_tenant(self, tenant_id):
        # FIX: validation défensive du tenant_id pour éviter les requêtes
        # silencieusement vides ou les injections via types inattendus.
        if tenant_id is None:
            raise ValidationError(_("tenant_id ne peut pas être None."))
        if not isinstance(tenant_id, UUID):
            try:
                tenant_id = UUID(str(tenant_id))
            except (ValueError, TypeError, AttributeError):
                raise ValidationError(
                    _("tenant_id doit être un UUID valide.")
                )
        return self.filter(tenant_id=tenant_id)


class TenantManager(models.Manager):
    """Manager sécurisé qui restreint automatiquement les requêtes au tenant courant."""

    def get_queryset(self):
        qs = TenantQuerySet(self.model, using=self._db)
        if is_tenant_bypassed():
            # Bypass explicite : accès cross-tenant (migrations, admin).
            return qs
        tenant_id = get_current_tenant_id()
        if tenant_id is None:
            # Fail-closed : aucune donnée exposée hors contexte tenant explicite.
            return qs.none()
        return qs.filter(tenant_id=tenant_id)


class TenantAwareModel(BaseModel):
    """
    Modèle abstrait pour toute entité appartenant à un Tenant (pâtisserie).
    Garantit l'isolation en lecture (TenantManager) et en écriture (save/clean).
    """

    tenant = models.ForeignKey(
        "tenants.Tenant",
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_set",
        db_index=True,
    )

    objects = TenantManager()
    unscoped_objects = models.Manager()

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        current_tenant_id = get_current_tenant_id()
        if not is_tenant_bypassed() and current_tenant_id is not None:
            if self.tenant_id and self.tenant_id != current_tenant_id:
                raise TenantIsolationError(
                    _("Accès refusé : tentative d'écriture inter-tenant détectée.")
                )

    def save(self, *args, **kwargs):
        current_tenant_id = get_current_tenant_id()

        # Assignation implicite depuis le contexte si absent.
        if self.tenant_id is None and current_tenant_id is not None:
            self.tenant_id = current_tenant_id

        if self.tenant_id is None:
            raise ValidationError(_("Le champ 'tenant' est obligatoire."))

        # FIX: le check de cohérence est aussi exécuté ici (et pas seulement
        # dans clean()) car Django n'appelle PAS clean() depuis save().
        if not is_tenant_bypassed() and current_tenant_id is not None:
            if self.tenant_id != current_tenant_id:
                raise TenantIsolationError(
                    _("Écriture bloquée : l'objet n'appartient pas au tenant courant.")
                )

        super().save(*args, **kwargs)


class BranchAwareModel(TenantAwareModel):
    """
    Modèle abstrait pour toute entité rattachée à une succursale spécifique.
    Vérifie la cohérence stricte entre branch.tenant_id et self.tenant_id.
    """

    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.PROTECT,
        related_name="%(app_label)s_%(class)s_set",
        db_index=True,
    )

    class Meta:
        abstract = True

    # -----------------------------------------------------------------------
    # Helpers internes
    # -----------------------------------------------------------------------
    def _get_branch_tenant_id(self) -> UUID:
        """
        Récupère le tenant_id de la succursale pointée par `branch_id`.

        Utilise `self.branch` (cache-friendly si select_related a été utilisé)
        et lève une ValidationError claire si la succursale n'existe pas.
        """
        try:
            return self.branch.tenant_id
        except ObjectDoesNotExist:
            raise ValidationError(
                _("La succursale sélectionnée n'existe pas.")
            )

    def _enforce_branch_tenant_consistency(self) -> None:
        """
        Garantit que (tenant_id, branch.tenant_id) sont cohérents.

        - Si tenant_id est None → on le dérive depuis la branche.
        - Sinon → on exige l'égalité stricte.
        """
        if not self.branch_id:
            return

        branch_tenant_id = self._get_branch_tenant_id()

        if self.tenant_id is None:
            self.tenant_id = branch_tenant_id
        elif self.tenant_id != branch_tenant_id:
            raise TenantIsolationError(
                _(
                    "Incohérence multi-tenant : la succursale appartient à un "
                    "autre tenant."
                )
            )

    # -----------------------------------------------------------------------
    # Hooks Django
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()
        if not self.branch_id:
            return
        # FIX: évite l'accès N+1 via self.branch si la relation n'est pas
        # déjà préchargée ; ici on accepte le coût d'une requête unique
        # contrôlée, avec un message d'erreur explicite si la branche
        # n'existe pas.
        try:
            branch_tenant_id = self.branch.tenant_id
        except ObjectDoesNotExist:
            raise ValidationError(
                _("La succursale sélectionnée n'existe pas.")
            )
        if self.tenant_id and branch_tenant_id != self.tenant_id:
            raise ValidationError(
                _("La succursale sélectionnée n'appartient pas à ce tenant.")
            )

    def save(self, *args, **kwargs):
        # FIX: la vérification branche↔tenant est désormais faite dans save()
        # et non uniquement dans clean() (qui n'est pas appelé par save()).
        self._enforce_branch_tenant_consistency()
        super().save(*args, **kwargs)