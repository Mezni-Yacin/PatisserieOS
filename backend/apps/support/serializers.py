"""Serializers SupportTicket et TicketMessage."""

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from apps.branches.models import Branch

from .models import SupportTicket, TicketMessage

User = get_user_model()


# ---------------------------------------------------------------------------
# Champs FK scoped — pattern habituel
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Champs FK scoped — pattern habituel
# ---------------------------------------------------------------------------
def _make_scoped_field(model_getter):
    """Field scoped basé sur le manager tenant-aware (TenantAwareModel)."""
    class ScopedField(serializers.PrimaryKeyRelatedField):
        def __init__(self, **kwargs):
            kwargs.setdefault("queryset", model_getter().none())
            kwargs.setdefault("pk_field", serializers.UUIDField())
            super().__init__(**kwargs)

        def get_queryset(self):
            return model_getter().all()

    return ScopedField


TenantScopedBranchField = _make_scoped_field(lambda: Branch.objects)


# ---------------------------------------------------------------------------
# TenantScopedTicketField
#
# FIX: `SupportTicket` hérite de `BaseModel` (pas `TenantAwareModel`) →
# `SupportTicket.objects.all()` renvoie TOUS les tenants. Il faut donc
# filtrer manuellement par `request.tenant` depuis le contexte du serializer.
# ---------------------------------------------------------------------------
class TenantScopedTicketField(serializers.PrimaryKeyRelatedField):
    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", SupportTicket.objects.none())
        kwargs.setdefault("pk_field", serializers.UUIDField())
        super().__init__(**kwargs)

    def get_queryset(self):
        request = self.context.get("request") if self.context else None
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            return SupportTicket.objects.none()
        return SupportTicket.objects.filter(tenant=tenant)


# ---------------------------------------------------------------------------
# SupportTicket — lecture (list)
# ---------------------------------------------------------------------------
class SupportTicketListSerializer(serializers.ModelSerializer):
    branch = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    created_by = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    assigned_to = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    is_open = serializers.BooleanField(read_only=True)

    class Meta:
        model = SupportTicket
        fields = (
            "id", "ticket_number", "subject",
            "category", "priority", "status", "is_open",
            "branch", "created_by", "assigned_to",
            "last_message_at",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# SupportTicket — CRUD
# ---------------------------------------------------------------------------
class SupportTicketSerializer(serializers.ModelSerializer):
    """
    Ticket de support.

    - `tenant` : read_only (injecté depuis request.tenant)
    - `ticket_number` : read_only (auto-généré dans `save()`)
    - `created_by` : read_only, auto-set = `request.user`
    - `assigned_to` : writable (FK vers un user — pas de scoping tenant
      car un ticket peut être assigné à un super admin PatisserieOS)
    - `status` : writable, **auto-gère** `resolved_at` / `closed_at` :
        * passage vers `resolved` → `resolved_at = now()`
        * passage vers `closed`   → `closed_at = now()` (et `resolved_at` si absent)
        * passage vers `open` / `in_progress` / `waiting_customer`
                                  → reset `resolved_at` et `closed_at`
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    branch = TenantScopedBranchField(
        required=False, allow_null=True, default=None
    )
    created_by = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    assigned_to = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=False, allow_null=True, default=None,
        pk_field=serializers.UUIDField(),
    )
    is_open = serializers.BooleanField(read_only=True)

    class Meta:
        model = SupportTicket
        fields = (
            "id", "tenant", "ticket_number", "subject",
            "category", "priority", "status", "is_open",
            "branch", "created_by", "assigned_to",
            "first_response_at", "resolved_at", "closed_at",
            "last_message_at",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "tenant", "ticket_number", "created_by",
            "first_response_at", "last_message_at",
            "created_at", "updated_at",
        )

    # ------------------------------------------------------------------ #
    # Validation
    # ------------------------------------------------------------------ #
    def validate_subject(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError(
                "Le sujet est obligatoire."
            )
        return value

    def validate(self, attrs):
        """Cohérence `closed_at >= resolved_at` (après auto-set)."""
        instance = getattr(self, "instance", None)

        # On calcule l'état final en tenant compte des timestamps auto-set
        effective = dict(attrs)
        if "status" in attrs:
            now = timezone.now()
            new_status = attrs["status"]
            if new_status == SupportTicket.Status.RESOLVED:
                if instance is None or not instance.resolved_at:
                    effective["resolved_at"] = now
                # On n'efface pas closed_at si fourni explicitement
            elif new_status == SupportTicket.Status.CLOSED:
                if instance is None or not instance.resolved_at:
                    effective.setdefault("resolved_at", now)
                if instance is None or not instance.closed_at:
                    effective.setdefault("closed_at", now)
            elif new_status in (
                SupportTicket.Status.OPEN,
                SupportTicket.Status.IN_PROGRESS,
                SupportTicket.Status.WAITING_CUSTOMER,
            ):
                effective["resolved_at"] = None
                effective["closed_at"] = None

        resolved_at = effective.get(
            "resolved_at",
            instance.resolved_at if instance else None,
        )
        closed_at = effective.get(
            "closed_at",
            instance.closed_at if instance else None,
        )

        if closed_at and resolved_at and closed_at < resolved_at:
            raise serializers.ValidationError({
                "closed_at": (
                    "La fermeture ne peut précéder la résolution."
                )
            })

        return attrs

    # ------------------------------------------------------------------ #
    # Auto-gestion des timestamps selon le status
    # ------------------------------------------------------------------ #
    def _apply_status_timestamps(self, validated_data, instance=None):
        if "status" not in validated_data:
            return
        new_status = validated_data["status"]
        now = timezone.now()

        if new_status == SupportTicket.Status.RESOLVED:
            if instance is None or not instance.resolved_at:
                validated_data["resolved_at"] = now

        elif new_status == SupportTicket.Status.CLOSED:
            if instance is None or not instance.resolved_at:
                validated_data["resolved_at"] = now
            if instance is None or not instance.closed_at:
                validated_data["closed_at"] = now

        elif new_status in (
            SupportTicket.Status.OPEN,
            SupportTicket.Status.IN_PROGRESS,
            SupportTicket.Status.WAITING_CUSTOMER,
        ):
            # Réouverture ou transition intermédiaire → reset
            validated_data["resolved_at"] = None
            validated_data["closed_at"] = None

    # ------------------------------------------------------------------ #
    # Création / mise à jour
    # ------------------------------------------------------------------ #
    def create(self, validated_data):
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None) if request else None
        if tenant is None:
            raise serializers.ValidationError(
                {"tenant": "Aucun tenant dans le contexte (X-Tenant-Slug requis)."}
            )
        validated_data["tenant"] = tenant

        if request and request.user and request.user.is_authenticated:
            validated_data["created_by"] = request.user

        self._apply_status_timestamps(validated_data, instance=None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        self._apply_status_timestamps(validated_data, instance=instance)
        return super().update(instance, validated_data)


# ---------------------------------------------------------------------------
# TicketMessage
# ---------------------------------------------------------------------------
class TicketMessageListSerializer(serializers.ModelSerializer):
    ticket_number = serializers.CharField(
        source="ticket.ticket_number", read_only=True
    )
    sender_email = serializers.EmailField(
        source="sender.email", read_only=True
    )

    class Meta:
        model = TicketMessage
        fields = (
            "id", "ticket", "ticket_number",
            "sender", "sender_email",
            "body", "is_internal_note",
            "created_at",
        )
        read_only_fields = fields


class TicketMessageSerializer(serializers.ModelSerializer):
    """
    Message sur un ticket de support.

    - `sender` : read_only, auto-set = `request.user`
    - `ticket` : FK scoped — un ticket d'un autre tenant → 400
    - `is_internal_note` : writable (visibilité côté client)
    - `attachment` : upload optionnel
    """

    ticket = TenantScopedTicketField()
    sender = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )

    class Meta:
        model = TicketMessage
        fields = (
            "id", "ticket", "sender",
            "body", "attachment", "is_internal_note",
            "edited_at",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "sender", "edited_at",
            "created_at", "updated_at",
        )
        extra_kwargs = {
            "attachment": {"required": False, "allow_null": True},
        }

    def validate_body(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError(
                "Le message ne peut pas être vide."
            )
        return value

    def create(self, validated_data):
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            raise serializers.ValidationError(
                {"sender": "Authentification requise pour poster un message."}
            )
        validated_data["sender"] = request.user
        return super().create(validated_data)