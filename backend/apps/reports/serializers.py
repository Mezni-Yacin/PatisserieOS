"""Serializers ReportExport."""

from rest_framework import serializers

from apps.branches.models import Branch

from .models import ReportExport


# ---------------------------------------------------------------------------
# Champ FK scoped — pattern habituel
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


TenantScopedBranchField = _make_scoped_field(lambda: Branch.objects)


# ---------------------------------------------------------------------------
# ReportExport — lecture (list)
# ---------------------------------------------------------------------------
class ReportExportListSerializer(serializers.ModelSerializer):
    branch = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    requested_by = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    is_ready = serializers.BooleanField(read_only=True)

    class Meta:
        model = ReportExport
        fields = (
            "id", "branch", "requested_by",
            "report_type", "export_format",
            "period_start", "period_end",
            "status", "is_ready",
            "created_at",
        )
        read_only_fields = fields


# ---------------------------------------------------------------------------
# ReportExport — CRUD
# ---------------------------------------------------------------------------
class ReportExportSerializer(serializers.ModelSerializer):
    """
    Export de rapport (créé par un utilisateur, généré par Celery).

    - `tenant` : read_only (injecté depuis request.tenant)
    - `requested_by` : read_only, auto-set = `request.user` à la création
    - `status`, `file`, `error_message` : read_only (pilotés par Celery)
    - `branch` : FK scoped, optionnel
    - `period_end >= period_start` : validé en `validate()`
    """

    tenant = serializers.PrimaryKeyRelatedField(
        read_only=True, pk_field=serializers.UUIDField()
    )
    branch = TenantScopedBranchField(
        required=False, allow_null=True, default=None
    )
    requested_by = serializers.PrimaryKeyRelatedField(
        read_only=True, allow_null=True, pk_field=serializers.UUIDField()
    )
    # FIX: property du modèle → doit être déclarée explicitement
    is_ready = serializers.BooleanField(read_only=True)

    class Meta:
        model = ReportExport
        fields = (
            "id", "tenant", "branch", "requested_by",
            "report_type", "export_format",
            "period_start", "period_end",
            "status", "file", "error_message",
            "is_ready",
            "created_at", "updated_at",
        )
        read_only_fields = (
            "id", "tenant", "requested_by",
            "status", "file", "error_message",
            "is_ready",
            "created_at", "updated_at",
        )

    # ------------------------------------------------------------------ #
    # Validation cross-field
    # ------------------------------------------------------------------ #
    def validate(self, attrs):
        instance = getattr(self, "instance", None)

        def get(field, default=None):
            if field in attrs:
                return attrs[field]
            if instance is not None:
                return getattr(instance, field, default)
            return default

        period_start = get("period_start")
        period_end = get("period_end")

        if period_start and period_end and period_end < period_start:
            raise serializers.ValidationError(
                {
                    "period_end": (
                        "La date de fin doit être postérieure ou égale à la "
                        "date de début."
                    )
                }
            )

        return attrs

    # ------------------------------------------------------------------ #
    # Création : auto-set tenant + requested_by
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
            validated_data["requested_by"] = request.user

        # NOTE: si vous voulez déclencher le job Celery immédiatement,
        # ajoutez ici (ou dans perform_create de la vue) :
        #   from apps.reports.tasks import export_report
        #   export_report.delay(report.pk)
        # Sinon, un cron/beat doit scanner les exports `status=pending`.
        return super().create(validated_data)