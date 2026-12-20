"""ViewSets DeliveryAddress et Delivery."""

from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Delivery, DeliveryAddress
from .serializers import (
    AssignSerializer,
    DeliverSerializer,
    DeliveryAddressListSerializer,
    DeliveryAddressSerializer,
    DeliveryListSerializer,
    DeliverySerializer,
    FailSerializer,
)


# ---------------------------------------------------------------------------
# DeliveryAddress
# ---------------------------------------------------------------------------
class DeliveryAddressViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/delivery-addresses/

    CRUD sur les adresses de livraison (tenant-scoped).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("recipient_name", "recipient_phone", "city", "address_line")
    filterset_fields = ("customer", "governorate", "is_default")
    ordering_fields = ("created_at", "is_default")
    ordering = ("-is_default", "-created_at")

    @property
    def required_permission(self):
        mapping = {
            "list": "deliveries.view",
            "retrieve": "deliveries.view",
            "create": "deliveries.assign",
            "update": "deliveries.assign",
            "partial_update": "deliveries.assign",
            "destroy": "deliveries.assign",
        }
        return mapping.get(self.action, "deliveries.view")

    def get_serializer_class(self):
        if self.action == "list":
            return DeliveryAddressListSerializer
        return DeliveryAddressSerializer

    def get_queryset(self):
        return DeliveryAddress.objects.select_related("customer").all()


# ---------------------------------------------------------------------------
# Delivery
# ---------------------------------------------------------------------------
class DeliveryViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """
    /api/v1/ops/deliveries/

    - `list`/`retrieve` : livraisons du tenant
    - `create` : créer pour une commande `delivery`
    - `update` : modifier zone/address/driver (avant assignation)
    - `assign` : PENDING → ASSIGNED (driver requis)
    - `pick_up` : ASSIGNED → PICKED_UP
    - `start` : PICKED_UP → IN_TRANSIT
    - `deliver` : IN_TRANSIT → DELIVERED (COD + preuve)
    - `fail` : → FAILED (raison requise)
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("order__order_number", "driver__email")
    filterset_fields = ("status", "driver", "branch", "delivery_zone")
    ordering_fields = ("created_at", "assigned_at", "delivered_at")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "deliveries.view",
            "retrieve": "deliveries.view",
            "create": "deliveries.assign",
            "update": "deliveries.assign",
            "partial_update": "deliveries.assign",
            "assign": "deliveries.assign",
            "pick_up": "deliveries.update_status",
            "start": "deliveries.update_status",
            "deliver": "deliveries.update_status",
            "fail": "deliveries.update_status",
        }
        return mapping.get(self.action, "deliveries.view")

    def get_serializer_class(self):
        if self.action == "list":
            return DeliveryListSerializer
        if self.action == "assign":
            return AssignSerializer
        if self.action == "deliver":
            return DeliverSerializer
        if self.action == "fail":
            return FailSerializer
        return DeliverySerializer

    def get_queryset(self):
        return Delivery.objects.select_related(
            "order", "branch", "driver", "delivery_zone", "delivery_address"
        ).all()

    # ------------------------------------------------------------------ #
    #  Actions
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        """POST /api/v1/ops/deliveries/{id}/assign/ — Body: {"driver": "<uuid>"}"""
        delivery = self.get_object()
        serializer = AssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            delivery.transition_to(
                "assigned", driver=serializer.validated_data["driver"]
            )
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            DeliverySerializer(delivery, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="pick-up")
    def pick_up(self, request, pk=None):
        """POST /api/v1/ops/deliveries/{id}/pick-up/"""
        delivery = self.get_object()
        try:
            delivery.transition_to("picked_up")
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            DeliverySerializer(delivery, context={"request": request}).data
        )

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        """POST /api/v1/ops/deliveries/{id}/start/"""
        delivery = self.get_object()
        try:
            delivery.transition_to("in_transit")
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            DeliverySerializer(delivery, context={"request": request}).data
        )

    @action(detail=True, methods=["post"])
    def deliver(self, request, pk=None):
        """
        POST /api/v1/ops/deliveries/{id}/deliver/

        Body optionnel : {"cod_amount_collected": "50.000", "proof_photo": <file>}
        """
        delivery = self.get_object()
        serializer = DeliverSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Applique les champs avant la transition (pour passer clean())
        if serializer.validated_data.get("cod_amount_collected") is not None:
            delivery.cod_amount_collected = serializer.validated_data[
                "cod_amount_collected"
            ]
        if serializer.validated_data.get("proof_photo"):
            delivery.proof_photo = serializer.validated_data["proof_photo"]

        try:
            delivery.transition_to("delivered")
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            DeliverySerializer(delivery, context={"request": request}).data
        )

    @action(detail=True, methods=["post"])
    def fail(self, request, pk=None):
        """POST /api/v1/ops/deliveries/{id}/fail/ — Body: {"failure_reason": "..."}"""
        delivery = self.get_object()
        serializer = FailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            delivery.transition_to(
                "failed",
                failure_reason=serializer.validated_data["failure_reason"],
            )
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            DeliverySerializer(delivery, context={"request": request}).data
        )