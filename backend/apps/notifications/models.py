"""Notifications multi-canal et jetons push."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel


# FIX: format d'un token Expo (relativement souple : commence par ExponentPushToken
# ou contient au moins 20 caractères). On garde une regex tolérante pour
# accommoder les évolutions d'Expo.
EXPO_TOKEN_VALIDATOR = RegexValidator(
    regex=r"^(ExponentPushToken\[[A-Za-z0-9_\-]+\]|[A-Za-z0-9_\-]{20,})$",
    message=_("Format de token push invalide."),
)


# ---------------------------------------------------------------------------
# Notification
# ---------------------------------------------------------------------------
class Notification(BaseModel):
    """Notification multi-canal (In-App WebSocket, Expo Push, Email, SMS, WhatsApp)."""

    class Channel(models.TextChoices):
        IN_APP = "in_app", _("In-App")
        PUSH = "push", _("Push Mobile")
        EMAIL = "email", _("Email")
        SMS = "sms", _("SMS")
        WHATSAPP = "whatsapp", _("WhatsApp")

    tenant = models.ForeignKey(
        "tenants.Tenant",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    channel = models.CharField(
        max_length=20,
        choices=Channel.choices,
        default=Channel.IN_APP,
        db_index=True,
    )
    event_type = models.CharField(max_length=60, db_index=True)
    title = models.JSONField(default=dict)
    body = models.JSONField(default=dict)
    data = models.JSONField(default=dict, blank=True)

    is_read = models.BooleanField(default=False, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notifications_notification"
        # FIX: verbose_name + ordering.
        verbose_name = _("Notification")
        verbose_name_plural = _("Notifications")
        ordering = ["-created_at"]
        constraints = [
            # FIX: is_read ↔ read_at cohérents.
            models.CheckConstraint(
                check=(
                    Q(is_read=True, read_at__isnull=False)
                    | Q(is_read=False, read_at__isnull=True)
                ),
                name="notification_is_read_consistency",
            ),
        ]
        indexes = [
            models.Index(fields=["recipient", "is_read", "created_at"]),
            # FIX: requête tenant-scopée (in-app feed d'un tenant).
            models.Index(fields=["tenant", "recipient", "is_read"]),
            # FIX: requête jobs d'envoi (retry des notifications non envoyées).
            models.Index(fields=["tenant", "channel", "sent_at"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"{self.event_type} → {self.recipient_id} [{self.channel}]"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: title + body non vides.
        if not isinstance(self.title, dict) or not self.title:
            raise ValidationError(
                {"title": _("Le titre doit contenir au moins une langue.")}
            )
        if not isinstance(self.body, dict) or not self.body:
            raise ValidationError(
                {"body": _("Le corps doit contenir au moins une langue.")}
            )

        # FIX: event_type non vide.
        if not self.event_type or not str(self.event_type).strip():
            raise ValidationError(
                {"event_type": _("Le type d'événement est obligatoire.")}
            )

        # FIX: data doit être un dict.
        if self.data is not None and not isinstance(self.data, dict):
            raise ValidationError(
                {"data": _("Les données doivent être un objet JSON.")}
            )

        # FIX: cohérence is_read ↔ read_at.
        if self.is_read and not self.read_at:
            raise ValidationError(
                {"read_at": _("Une notification lue doit avoir read_at.")}
            )
        if not self.is_read and self.read_at:
            raise ValidationError(
                {"is_read": _("Une notification avec read_at doit être marquée lue.")}
            )

        # FIX: read_at / sent_at dans le futur.
        now = timezone.now()
        if self.read_at and self.read_at > now:
            raise ValidationError(
                {"read_at": _("La date de lecture ne peut pas être dans le futur.")}
            )
        if self.sent_at and self.sent_at > now:
            raise ValidationError(
                {"sent_at": _("La date d'envoi ne peut pas être dans le futur.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    # -----------------------------------------------------------------------
    # Helpers métier
    # -----------------------------------------------------------------------
    def mark_as_read(self) -> None:
        """Marque la notification comme lue (idempotent)."""
        if self.is_read:
            return
        self.is_read = True
        self.read_at = timezone.now()
        self.save(update_fields=["is_read", "read_at", "updated_at"])

    def mark_as_sent(self) -> None:
        """Marque la notification comme envoyée par le provider."""
        if self.sent_at:
            return
        self.sent_at = timezone.now()
        self.save(update_fields=["sent_at", "updated_at"])


# ---------------------------------------------------------------------------
# DeviceToken
# ---------------------------------------------------------------------------
class DeviceToken(BaseModel):
    """Jeton Expo Push pour l'application mobile Android / iOS."""

    class Platform(models.TextChoices):
        ANDROID = "android", _("Android")
        IOS = "ios", _("iOS")
        WEB = "web", _("Web")

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="device_tokens",
    )
    # FIX: validation du format du token.
    token = models.CharField(
        max_length=255,
        unique=True,
        validators=[EXPO_TOKEN_VALIDATOR],
    )
    platform = models.CharField(max_length=15, choices=Platform.choices)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        db_table = "notifications_device_token"
        # FIX: verbose_name + ordering.
        verbose_name = _("Jeton d'appareil")
        verbose_name_plural = _("Jetons d'appareil")
        ordering = ["-created_at"]
        constraints = [
            # FIX: un seul token actif par (user, platform).
            # NOTE: si le métier accepte plusieurs appareils par plateforme,
            # retirer cette contrainte.
            models.UniqueConstraint(
                fields=["user", "platform"],
                condition=Q(is_active=True),
                name="unique_active_token_per_user_platform",
            ),
        ]
        indexes = [
            # FIX: requête « tokens actifs d'un user ».
            models.Index(fields=["user", "is_active"]),
            # FIX: requête « envoi massif par plateforme ».
            models.Index(fields=["platform", "is_active"]),
        ]

    def __str__(self) -> str:
        # FIX: __str__ manquant.
        return f"{self.user_id} [{self.platform}] {self.token[:16]}…"

    # -----------------------------------------------------------------------
    # Validation métier
    # -----------------------------------------------------------------------
    def clean(self):
        super().clean()

        # FIX: token non vide.
        if not self.token or not str(self.token).strip():
            raise ValidationError(
                {"token": _("Le token push est obligatoire.")}
            )

    # -----------------------------------------------------------------------
    # Persistance
    # -----------------------------------------------------------------------
    def save(self, *args, **kwargs):
        # FIX: normalisation du token.
        if self.token:
            self.token = self.token.strip()

        self.full_clean()
        super().save(*args, **kwargs)