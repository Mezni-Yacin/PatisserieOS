"""ViewSets AuditLog (read-only)."""

from django.db.models import Count
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import AuditLog
from .serializers import AuditLogListSerializer, AuditLogSerializer


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    /api/v1/audit/audit-logs/

    Lecture seule — `AuditLog` est **immuable** (cf. `save()` / `delete()`
    du modèle). Aucune écriture n'est possible via l'API.

    Isolation tenant **manuelle** : `AuditLog` hérite de `BaseModel`
    (pas `TenantAwareModel`) → `objects.all()` renvoie tous les tenants.

    Filtres :
      - `severity` : info / warning / critical
      - `action` : ex. "invoice.issued"
      - `entity_type` : ex. "Invoice", "Order"
      - `entity_id`
      - `actor` : UUID d'un user
      - `request_id`
      - `date_from` / `date_to` (query params, format YYYY-MM-DD)

    Actions :
      - `summary` : compteurs par sévérité + top actions (filtres appliqués)
      - `by_entity` : historique d'une entité (`?entity_type=&entity_id=`)

    Permissions : `audit.view` (BUSINESS_OWNER uniquement).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = (
        "severity", "action", "entity_type", "entity_id",
        "actor", "request_id",
    )
    ordering_fields = ("created_at", "severity")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "audit.view",
            "retrieve": "audit.view",
            "summary": "audit.view",
            "by_entity": "audit.view",
        }
        return mapping.get(self.action, "audit.view")

    def get_serializer_class(self):
        if self.action == "list":
            return AuditLogListSerializer
        if self.action == "by_entity":
            return AuditLogListSerializer
        return AuditLogSerializer

    def get_queryset(self):
        """
        FIX: `AuditLog` est `BaseModel` (non tenant-aware) → filtre manuel
        obligatoire par `request.tenant`. Sans ce filtre, tous les logs de
        tous les tenants seraient exposés.
        """
        tenant = getattr(self.request, "tenant", None)
        qs = AuditLog.objects.select_related("tenant", "branch", "actor")

        if tenant is not None:
            qs = qs.filter(tenant=tenant)
        else:
            qs = qs.none()

        # Date range (created_at)
        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)

        return qs

    # ------------------------------------------------------------------ #
    # Action : compteurs par sévérité + top actions
    # ------------------------------------------------------------------ #
    @action(detail=False, methods=["get"])
    def summary(self, request):
        """
        GET /api/v1/audit/audit-logs/summary/

        Filtres : mêmes que la liste (severity, action, date_from, etc.).

        Retourne :
          - `count` : total des logs filtrés
          - `by_severity` : dict {severity: count}
          - `top_actions` : top 10 des actions les plus fréquentes
        """
        qs = self.filter_queryset(self.get_queryset())

        total = qs.count()

        # Par sévérité
        sev_raw = qs.values("severity").annotate(count=Count("id"))
        by_severity = {
            row["severity"]: row["count"] for row in sev_raw
        }

        # Top actions
        top_actions = list(
            qs.values("action")
            .annotate(count=Count("id"))
            .order_by("-count")[:10]
        )

        return Response({
            "count": total,
            "by_severity": by_severity,
            "top_actions": top_actions,
        })

    # ------------------------------------------------------------------ #
    # Action : historique d'une entité
    # ------------------------------------------------------------------ #
    # ------------------------------------------------------------------ #
    # Action : historique d'une entité
    # ------------------------------------------------------------------ #
    @action(detail=False, methods=["get"], url_path="by-entity")
    def by_entity(self, request):
        """
        GET /api/v1/audit/audit-logs/by-entity/?entity_type=<str>&entity_id=<str>

        Retourne l'historique paginé des logs pour une entité donnée.
        Format de réponse (toujours identique, avec ou sans pagination
        globale) : `{entity_type, entity_id, count, results[, next, previous]}`.
        """
        entity_type = request.query_params.get("entity_type")
        entity_id = request.query_params.get("entity_id")

        if not entity_type or not entity_id:
            return Response(
                {
                    "detail": (
                        "Les paramètres `entity_type` et `entity_id` sont "
                        "obligatoires."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        qs = self.get_queryset().filter(
            entity_type=entity_type,
            entity_id=entity_id,
        )

        # FIX: extrait `count`/`next`/`previous` du paginateur puis
        # enveloppe dans le dict custom (au lieu d'utiliser
        # `get_paginated_response` qui renvoie un format plat).
        page = self.paginate_queryset(qs)
        if page is not None:
            serializer = AuditLogListSerializer(
                page, many=True, context={"request": request}
            )
            paginated = self.get_paginated_response(serializer.data).data
            return Response({
                "entity_type": entity_type,
                "entity_id": entity_id,
                "count": paginated["count"],
                "next": paginated.get("next"),
                "previous": paginated.get("previous"),
                "results": paginated["results"],
            })

        serializer = AuditLogListSerializer(
            qs, many=True, context={"request": request}
        )
        return Response({
            "entity_type": entity_type,
            "entity_id": entity_id,
            "count": qs.count(),
            "results": serializer.data,
        })