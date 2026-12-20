"""ViewSets Purchase et PurchaseItem."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.api.permissions import HasRBACPermission, HasTenantAccess

from .models import Purchase, PurchaseItem
from .serializers import (
    CancelPurchaseSerializer,
    PurchaseCreateSerializer,
    PurchaseItemListSerializer,
    PurchaseItemSerializer,
    PurchaseListSerializer,
    PurchaseSerializer,
    ReceivePurchaseSerializer,
)


def _recompute_purchase_totals(purchase):
    """Recalcule `subtotal`/`total_amount` depuis les items (DRAFT only)."""
    if purchase.status != Purchase.Status.DRAFT:
        return
    subtotal = (
        PurchaseItem.unscoped_objects
        .filter(purchase_id=purchase.pk)
        .aggregate(total=Sum("total_cost"))["total"]
        or Decimal("0.000")
    )
    Purchase.unscoped_objects.filter(pk=purchase.pk).update(
        subtotal=subtotal,
        total_amount=subtotal + purchase.tax_total,
    )


# ---------------------------------------------------------------------------
# Purchase
# ---------------------------------------------------------------------------
class PurchaseViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/purchases/

    - `list`/`retrieve` : bons de commande du tenant
    - `create` : créer un DRAFT (avec `items` nested ou vide)
    - `update`/`destroy` : possible uniquement pour DRAFT
    - `order` : DRAFT → ORDERED
    - `receive` : ORDERED/PARTIALLY_RECEIVED → ajouter des quantités reçues
    - `cancel` : → CANCELLED
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    search_fields = ("purchase_number", "supplier__name")
    filterset_fields = ("status", "supplier", "branch")
    ordering_fields = ("order_date", "created_at", "total_amount")
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "purchases.view",
            "retrieve": "purchases.view",
            "create": "purchases.create",
            "update": "purchases.create",
            "partial_update": "purchases.create",
            "destroy": "purchases.create",
            "order": "purchases.create",
            "receive": "purchases.receive",
            "cancel": "purchases.cancel",
        }
        return mapping.get(self.action, "purchases.view")

    def get_serializer_class(self):
        if self.action == "list":
            return PurchaseListSerializer
        if self.action == "create":
            return PurchaseCreateSerializer
        if self.action == "receive":
            return ReceivePurchaseSerializer
        if self.action == "cancel":
            return CancelPurchaseSerializer
        return PurchaseSerializer

    def get_queryset(self):
        return Purchase.objects.select_related(
            "supplier", "branch", "created_by"
        ).prefetch_related("items__ingredient")

    # ------------------------------------------------------------------ #
    #  create (avec items nested)
    # ------------------------------------------------------------------ #
    def create(self, request, *args, **kwargs):
        serializer = PurchaseCreateSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        items_data = data.pop("items", [])
        tenant = getattr(request, "tenant", None)
        if tenant is None:
            return Response(
                {"error": "Aucun tenant dans le contexte."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            purchase = Purchase.objects.create(
                tenant=tenant,
                subtotal=Decimal("0.000"),
                tax_total=Decimal("0.000"),
                total_amount=Decimal("0.000"),
                created_by=request.user if request.user.is_authenticated else None,
                **data,
            )
            for item_data in items_data:
                item_data = dict(item_data)
                # FIX: quantize à 3 décimales
                item_data["total_cost"] = (
                    item_data["quantity_ordered"] * item_data["unit_cost"]
                ).quantize(Decimal("0.001"))
                item_data["quantity_received"] = Decimal("0.000")
                PurchaseItem.objects.create(
                    tenant=tenant, purchase=purchase, **item_data
                )

            _recompute_purchase_totals(purchase)
            purchase.refresh_from_db()

        return Response(
            PurchaseSerializer(purchase, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    # ------------------------------------------------------------------ #
    #  update / destroy (DRAFT only)
    # ------------------------------------------------------------------ #
    def update(self, request, *args, **kwargs):
        purchase = self.get_object()
        if purchase.status != Purchase.Status.DRAFT:
            return Response(
                {"error": "Seul un DRAFT peut être modifié."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        purchase = self.get_object()
        if purchase.status != Purchase.Status.DRAFT:
            return Response(
                {"error": "Seul un DRAFT peut être supprimé."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)

    # ------------------------------------------------------------------ #
    #  order
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def order(self, request, pk=None):
        """POST /api/v1/ops/purchases/{id}/order/ — DRAFT → ORDERED."""
        purchase = self.get_object()

        if not purchase.items.exists():
            return Response(
                {"error": "Un bon doit avoir au moins une ligne pour être commandé."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            purchase.transition_to("ordered")
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            PurchaseSerializer(purchase, context={"request": request}).data
        )

    # ------------------------------------------------------------------ #
    #  receive
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        """
        POST /api/v1/ops/purchases/{id}/receive/

        Body : {"items": [{"id": "<uuid>", "quantity": "10.000",
                           "lot_number": "...", "expiry_date": "..."}]}

        Chaque `quantity` est un **delta** ajouté à `quantity_received`.
        Passe le statut à PARTIALLY_RECEIVED ou RECEIVED selon les cumuls.
        """
        purchase = self.get_object()

        if purchase.status not in (
            Purchase.Status.ORDERED,
            Purchase.Status.PARTIALLY_RECEIVED,
        ):
            return Response(
                {"error": f"Impossible de réceptionner un bon en statut '{purchase.status}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ReceivePurchaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        items_payload = serializer.validated_data["items"]

        with transaction.atomic():
            # Vérifier que tous les ids appartiennent à ce purchase
            item_ids = [str(p["id"]) for p in items_payload]
            items_qs = {
                str(i.pk): i
                for i in PurchaseItem.unscoped_objects.filter(
                    purchase_id=purchase.pk, pk__in=item_ids
                )
            }
            if len(items_qs) != len(set(item_ids)):
                return Response(
                    {"error": "Une ou plusieurs lignes n'appartiennent pas à ce bon."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Appliquer les deltas
            for payload in items_payload:
                item = items_qs[str(payload["id"])]
                new_qty = item.quantity_received + payload["quantity"]
                if new_qty > item.quantity_ordered:
                    return Response(
                        {
                            "error": (
                                f"Quantité reçue ({new_qty}) > commandée "
                                f"({item.quantity_ordered}) pour {item.ingredient.sku}."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                item.quantity_received = new_qty
                if payload.get("lot_number") is not None:
                    item.lot_number = payload["lot_number"].strip().upper() or None
                if payload.get("expiry_date") is not None:
                    item.expiry_date = payload["expiry_date"]
                item.save()

            # FIX: re-query les items depuis la DB (le cache prefetch est
            # périmé car on a update les items dans la transaction courante).
            all_received = True
            any_received = False
            fresh_items = PurchaseItem.unscoped_objects.filter(
                purchase_id=purchase.pk
            )
            for it in fresh_items:
                if it.quantity_received >= it.quantity_ordered:
                    any_received = True
                elif it.quantity_received > 0:
                    any_received = True
                    all_received = False
                else:
                    all_received = False

            if all_received:
                new_status = Purchase.Status.RECEIVED
            elif any_received:
                new_status = Purchase.Status.PARTIALLY_RECEIVED
            else:
                new_status = Purchase.Status.ORDERED

            if new_status != purchase.status:
                purchase.transition_to(new_status)

            purchase.refresh_from_db()

        return Response(
            PurchaseSerializer(purchase, context={"request": request}).data
        )

    # ------------------------------------------------------------------ #
    #  cancel
    # ------------------------------------------------------------------ #
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """POST /api/v1/ops/purchases/{id}/cancel/"""
        purchase = self.get_object()
        serializer = CancelPurchaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.get("reason", "")

        try:
            purchase.transition_to("cancelled")
        except Exception as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if reason:
            purchase.notes = (purchase.notes + f"\nAnnulation: {reason}").strip()
            purchase.save(update_fields=["notes", "updated_at"])

        return Response(
            PurchaseSerializer(purchase, context={"request": request}).data
        )


# ---------------------------------------------------------------------------
# PurchaseItem
# ---------------------------------------------------------------------------
class PurchaseItemViewSet(viewsets.ModelViewSet):
    """
    /api/v1/ops/purchase-items/

    CRUD sur les lignes d'un bon. **Autant que le bon est en DRAFT**.

    ⚠️ Le check `purchase.status == DRAFT` est fait dans le serializer
    (`PurchaseItemSerializer.validate()`) pour la création/mise à jour, et
    dupliqué ici pour `perform_update`/`perform_destroy` (défense en
    profondeur + `ValidationError` au lieu d'`Exception` → 400 au lieu de 500).
    """

    permission_classes = [IsAuthenticated, HasTenantAccess, HasRBACPermission]
    filterset_fields = ("purchase", "ingredient")
    ordering_fields = ("created_at",)
    ordering = ("-created_at",)

    @property
    def required_permission(self):
        mapping = {
            "list": "purchases.view",
            "retrieve": "purchases.view",
            "create": "purchases.create",
            "update": "purchases.create",
            "partial_update": "purchases.create",
            "destroy": "purchases.create",
        }
        return mapping.get(self.action, "purchases.view")

    def get_serializer_class(self):
        if self.action == "list":
            return PurchaseItemListSerializer
        return PurchaseItemSerializer

    def get_queryset(self):
        return PurchaseItem.objects.select_related(
            "purchase", "ingredient"
        ).all()

    # ------------------------------------------------------------------ #
    #  Hooks Django — Validation en profondeur
    # ------------------------------------------------------------------ #
    def perform_create(self, serializer):
        """
        FIX: check `purchase.status == DRAFT` en défense en profondeur.
        (Le serializer `validate()` rejette déjà en amont, mais on confirme.)
        """
        purchase = serializer.validated_data.get("purchase")
        if purchase is not None and purchase.status != Purchase.Status.DRAFT:
            raise ValidationError(
                "Seul un bon en statut 'draft' accepte des modifications de lignes."
            )
        item = serializer.save()
        _recompute_purchase_totals(item.purchase)

    def perform_update(self, serializer):
        purchase = serializer.instance.purchase
        if purchase.status != Purchase.Status.DRAFT:
            # FIX: ValidationError (→ 400) au lieu d'Exception (→ 500)
            raise ValidationError(
                "Seul un bon en statut 'draft' accepte des modifications de lignes."
            )
        item = serializer.save()
        _recompute_purchase_totals(purchase)

    def perform_destroy(self, instance):
        purchase = instance.purchase
        if purchase.status != Purchase.Status.DRAFT:
            # FIX: ValidationError (→ 400) au lieu d'Exception (→ 500)
            raise ValidationError(
                "Seul un bon en statut 'draft' accepte la suppression de lignes."
            )
        instance.delete()
        _recompute_purchase_totals(purchase)