from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel


class AuditLog(BaseModel):
    """
    Journal d'audit immuable des opérations sensibles (finances, stock, RBAC, SaaS).

    ⚠️ Immuabilité : les UPDATE et DELETE sont interdits au niveau applicatif.
    Un trigger DB (BEFORE UPDATE/DELETE → RAISE) est recommandé en production.
    """

    class Severity(models.TextChoices):
        INFO = "info", _("Information")
        WARNING = "warning", _("Avertissement")
        CRITICAL = "critical", _("Critique")

    tenant = models.ForeignKey(
        "tenants.Tenant",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
        verbose_name=_("Locataire"),
    )
    branch = models.ForeignKey(
        "branches.Branch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
        verbose_name=_("Succursale"),
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
        verbose_name=_("Acteur"),
    )
    # Snapshot de l'acteur pour conserver la trace après suppression du compte
    actor_label = models.CharField(
        _("Libellé acteur (snapshot)"),
        max_length=150,
        blank=True,
        help_text=_("Ex. : email ou username au moment de l'action."),
    )

    action = models.CharField(_("Action"), max_length=100, db_index=True)
    entity_type = models.CharField(_("Type d'entité"), max_length=80, db_index=True)
    entity_id = models.CharField(_("ID d'entité"), max_length=64, db_index=True)

    changes = models.JSONField(
        _("Changements"),
        default=dict,
        blank=True,
        help_text=_(
            "Format attendu : {\"<champ>\": {\"old\": <valeur>, \"new\": <valeur>}}. "
            "Les valeurs sensibles doivent être masquées côté applicatif."
        ),
    )

    severity = models.CharField(
        _("Sévérité"),
        max_length=10,
        choices=Severity.choices,
        default=Severity.INFO,
        db_index=True,
    )

    ip_address = models.GenericIPAddressField(_("Adresse IP"), null=True, blank=True)
    user_agent = models.CharField(_("User-Agent"), max_length=300, blank=True)
    request_id = models.CharField(
        _("ID de requête"),
        max_length=64,
        blank=True,
        db_index=True,
        help_text=_("Corrélation des logs d'une même requête HTTP."),
    )

    class Meta:
        db_table = "audit_logs_log"
        verbose_name = _("Journal d'audit")
        verbose_name_plural = _("Journaux d'audit")
        ordering = ("-created_at",)
        get_latest_by = "created_at"
        indexes = [
            # Historique d'une entité précise (le plus fréquent)
            models.Index(
                fields=["tenant", "entity_type", "entity_id", "created_at"],
                name="aud_tnt_entity_created_idx",   # 27 car.
            ),
            # Timeline par acteur
            models.Index(
                fields=["actor", "created_at"],
                name="aud_actor_created_idx",        # 23 car.
            ),
            # Timeline par action (filtrée par tenant)
            models.Index(
                fields=["tenant", "action", "created_at"],
                name="aud_tnt_action_created_idx",   # 28 car.
            ),
            # Filtre global par période (Super Admin, cross-tenant)
            models.Index(
                fields=["created_at"],
                name="aud_created_idx",              # 17 car.
            ),
            # Corrélation par requête
            models.Index(
                fields=["request_id"],
                name="aud_request_id_idx",           # 20 car.
            ),
            # Sévérité (alerting)
            models.Index(
                fields=["severity", "created_at"],
                name="aud_severity_created_idx",     # 27 car.
            ),
        ]

    def __str__(self) -> str:
        return f"[{self.created_at:%Y-%m-%d %H:%M:%S}] {self.action} {self.entity_type}#{self.entity_id}"

    # ------------------------------------------------------------------ #
    #  Immuabilité                                                        #
    # ------------------------------------------------------------------ #
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError(_("Un journal d'audit est immuable : modification interdite."))
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError(_("Un journal d'audit est immuable : suppression interdite."))

    # ------------------------------------------------------------------ #
    #  Helpers                                                            #
    # ------------------------------------------------------------------ #
    @property
    def is_critical(self) -> bool:
        return self.severity == self.Severity.CRITICAL