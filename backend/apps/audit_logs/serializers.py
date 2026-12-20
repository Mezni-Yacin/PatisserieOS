"""Serializers AuditLog (read-only)."""

from rest_framework import serializers

from .models import AuditLog


# ---------------------------------------------------------------------------
# AuditLog — lecture (list)
# ---------------------------------------------------------------------------
class AuditLogListSerializer(serializers.ModelSerializer):
    """Version allégée pour les listings (sans `changes` ni `user_agent`)."""

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    branch = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    actor = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    is_critical = serializers.BooleanField(read_only=True)

    class Meta:
        model = AuditLog
        fields = (
            "id", "tenant", "branch", "actor", "actor_label",
            "action", "entity_type", "entity_id",
            "severity", "is_critical",
            "ip_address", "request_id",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# AuditLog — détail (retrieve)
# ---------------------------------------------------------------------------
class AuditLogSerializer(serializers.ModelSerializer):
    """
    Journal d'audit — lecture seule.

    `AuditLog` est **immuable** (`save()` refuse toute modification,
    `delete()` lève toujours). L'API ne fait que restituer les entrées
    écrites par les services internes / signaux.

    Tous les champs sont read_only (générés par le métier, pas par le client).
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    branch = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    actor = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    is_critical = serializers.BooleanField(read_only=True)

    class Meta:
        model = AuditLog
        fields = (
            "id", "tenant", "branch", "actor", "actor_label",
            "action", "entity_type", "entity_id",
            "changes", "severity", "is_critical",
            "ip_address", "user_agent", "request_id",
            "created_at",
        )
        read_only_fields = fields