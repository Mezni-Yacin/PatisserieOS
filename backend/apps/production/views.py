"""ViewSets ProductionStatus et ProductionTask."""

from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import ProductionStatus, ProductionTask
from .serializers import (
    AssignTaskSerializer,
    ProductionStatusListSerializer,
    ProductionStatusSerializer,
    ProductionTaskListSerializer,
    ProductionTaskSerializer,
    UpdateTaskStatusSerializer,
)


# ---------------------------------------------------------------------------
# ProductionStatus
# ---------------------------------------------------------------------------
class ProductionStatusViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/production-statuses/

    CRUD sur les statuts du workflow KDS.
    Permissions :
      - `production.view` : list/retrieve
      - `production.manage_statuses` : create/update/delete
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("code", "name")
    filterset_fields = ("is_initial", "is_final")
    ordering_fields = ("sort_order", "created_at")
    ordering = ("sort_order", "created_at")

    @property
    def required_permission(self):
        mapping = {
            "list": "production.view",
            "retrieve": "production.view",
            "create": "production.manage_statuses",
            "update": "production.manage_statuses",
            "partial_update": "production.manage_statuses",
            "destroy": "production.manage_statuses",
        }
        return mapping.get(self.action, "production.view")

    def get_serializer_class(self):
        if self.action == "list":
            return ProductionStatusListSerializer
        return ProductionStatusSerializer

    def get_queryset(self):
        return ProductionStatus.objects.all()


# ---------------------------------------------------------------------------
# ProductionTask
# ---------------------------------------------------------------------------
class ProductionTaskViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/production-tasks/

    - `list`/`retrieve` : tâches du tenant
    - `create` : créer une tâche (auto-branch depuis order, auto-status initial)
    - `assign` : assigner un chef
    - `update_status` : changer le statut (gère started_at / completed_at)
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = (
        "product__slug", "order__order_number", "assigned_chef__email",
    )
    filterset_fields = (
        "status", "priority", "branch", "assigned_chef", "order",
    )
    ordering_fields = ("due_at", "created_at", "priority")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "production.view",
            "retrieve": "production.view",
            "create": "production.create",
            "update": "production.create",
            "partial_update": "production.create",
            "destroy": "production.create",
            "assign": "production.assign",
            "update_status": "production.update_status",
        }
        return mapping.get(self.action, "production.view")

    def get_serializer_class(self):
        if self.action == "list":
            return ProductionTaskListSerializer
        if self.action == "assign":
            return AssignTaskSerializer
        if self.action == "update_status":
            return UpdateTaskStatusSerializer
        return ProductionTaskSerializer

    def get_queryset(self):
        return ProductionTask.objects.select_related(
            "branch", "order", "product", "variant", "status", "assigned_chef"
        ).all()

    # ------------------------------------------------------------------ #
    #  Actions
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        """POST /api/v1/ops/production-tasks/{id}/assign/"""
        task = self.get_object()
        serializer = AssignTaskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        task.assigned_chef = serializer.validated_data["chef"]
        task.save()

        return Response(
            ProductionTaskSerializer(task, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="update-status")
    def update_status(self, request, pk=None):
        """
        POST /api/v1/ops/production-tasks/{id}/update-status/

        Body : {"status": "<uuid>"}

        Gère automatiquement `started_at` / `completed_at` selon les
        drapeaux `is_initial` / `is_final` du nouveau statut :
          - passage vers `is_final` → `completed_at = now` (+ `started_at` si absent)
          - passage vers `is_initial` → `started_at = None`, `completed_at = None`
          - passage vers un statut intermédiaire → `completed_at = None`
        """
        task = self.get_object()
        serializer = UpdateTaskStatusSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        new_status = serializer.validated_data["status"]

        now = timezone.now()

        # Passage vers un statut final → renseigne completed_at (et started_at)
        if new_status.is_final:
            if not task.completed_at:
                task.completed_at = now
            if not task.started_at:
                task.started_at = now
        # Passage vers un statut initial → réinitialise les timestamps
        elif new_status.is_initial:
            task.started_at = None
            task.completed_at = None
        # Passage vers un statut intermédiaire → efface completed_at
        else:
            if task.completed_at:
                task.completed_at = None

        task.status = new_status
        task.save()

        return Response(
            ProductionTaskSerializer(task, context={"request": request}).data
        )