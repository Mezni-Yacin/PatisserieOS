"""Serializers Notification et DeviceToken."""

import re

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from .models import DeviceToken, Notification

User = get_user_model()

# FIX: regex dupliquée depuis le modèle pour validation précoce côté DRF
# (évite d'attendre full_clean() dans save()).
EXPO_TOKEN_RE = re.compile(
    r"^(ExponentPushToken\[[A-Za-z0-9_\-]+\]|[A-Za-z0-9_\-]{20,})$"
)


# ---------------------------------------------------------------------------
# Champs FK scoped (pattern habituel)
# ---------------------------------------------------------------------------
def _make_scoped_field(model_getter):
    class ScopedField(serializers.PrimaryKeyRelatedField):
        def __init__(self, **kwargs):
            kwargs.setdefault("queryset", model_getter().none())
            kwargs.setdefault("pk_field", serializers.UUIDField())
            super().__init__(**kwargs)

        def get_queryset(self):
            return model_getter().all()

    return ScopedField


TenantScopedRecipientField = _make_scoped_field(lambda: User.objects)


# ---------------------------------------------------------------------------
# Notification — lecture (list)
# ---------------------------------------------------------------------------
class NotificationListSerializer(serializers.ModelSerializer):
    recipient_email = serializers.EmailField(
        source="recipient.email", read_only=True
    )

    class Meta:
        model = Notification
        fields = (
            "id", "recipient", "recipient_email",
            "channel", "event_type",
            "title", "body",
            "is_read", "read_at", "sent_at",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# Notification — CRUD
# ---------------------------------------------------------------------------
class NotificationSerializer(serializers.ModelSerializer):
    """
    Notification multi-canal.

    - `tenant` : read_only (injecté depuis request.tenant s'il existe)
    - `recipient` : FK scoped requis (owner/manager envoie à un user)
    - `read_at` / `sent_at` : read_only — auto-géré :
        * `read_at` : synchronisé avec `is_read` (CheckConstraint
          `notification_is_read_consistency`)
        * `sent_at` : set par le provider (webhook / job)
    - `is_read` : writable (PATCH `{"is_read": true}` met `read_at = now()`)
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    recipient = TenantScopedRecipientField()

    class Meta:
        model = Notification
        fields = (
            "id", "tenant", "recipient",
            "channel", "event_type",
            "title", "body", "data",
            "is_read", "read_at", "sent_at",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "read_at", "sent_at",
            "created_at", "updated_at",
        )
        extra_kwargs = {
            "data": {"required": False},
        }

    # ------------------------------------------------------------------ #
    # Validation des champs
    # ------------------------------------------------------------------ #
    def validate_title(self, value):
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError(
                "Le titre doit contenir au moins une langue."
            )
        return value

    def validate_body(self, value):
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError(
                "Le corps doit contenir au moins une langue."
            )
        return value

    def validate_event_type(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError(
                "Le type d'événement est obligatoire."
            )
        return value

    def validate_data(self, value):
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError(
                "Les données doivent être un objet JSON."
            )
        return value

    # ------------------------------------------------------------------ #
    # Auto-gestion de read_at selon is_read
    # ------------------------------------------------------------------ #
    def _apply_read_timestamp(self, validated_data, instance=None):
        """
        Maintient la cohérence `is_read ↔ read_at` (CheckConstraint
        `notification_is_read_consistency`).

        - is_read=True + read_at absent → read_at = now()
        - is_read=True + read_at déjà set → préservé
        - is_read=False → read_at = None
        """
        if "is_read" not in validated_data:
            return
        new_is_read = validated_data["is_read"]
        if new_is_read:
            if instance is None or not instance.read_at:
                validated_data["read_at"] = timezone.now()
        else:
            validated_data["read_at"] = None

    # ------------------------------------------------------------------ #
    # Création / mise à jour
    # ------------------------------------------------------------------ #
    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is not None:
            validated_data["tenant"] = tenant
        self._apply_read_timestamp(validated_data, instance=None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        self._apply_read_timestamp(validated_data, instance=instance)
        return super().update(instance, validated_data)


# ---------------------------------------------------------------------------
# DeviceToken
# ---------------------------------------------------------------------------
class DeviceTokenListSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceToken
        fields = (
            "id", "platform", "is_active", "created_at",
        )
        read_only_fields = fields


class DeviceTokenSerializer(serializers.ModelSerializer):
    """
    Jeton Expo Push de l'appareil courant.

    - `user` : implicite = `request.user` (jamais dans le payload)
    - `token` : CharField explicite + validation regex précoce
    - Le queryset du viewset est filtré sur `user=request.user` →
      un utilisateur ne peut voir/modifier que ses propres jetons.
    """

    # FIX: déclaré explicitement + validation regex précoce
    token = serializers.CharField(max_length=255)

    class Meta:
        model = DeviceToken
        fields = (
            "id", "token", "platform", "is_active",
            "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_token(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Le token est obligatoire.")
        if not EXPO_TOKEN_RE.match(value):
            raise serializers.ValidationError("Format de token push invalide.")
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            raise serializers.ValidationError(
                {"user": "Authentification requise pour enregistrer un token."}
            )
        validated_data["user"] = request.user
        return super().create(validated_data)