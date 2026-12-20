"""Exception handler DRF — transforme les BusinessError en HTTP 400."""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from apps.core.exceptions import BusinessError


def api_exception_handler(exc, context):
    # 1. BusinessError → 400
    if isinstance(exc, BusinessError):
        return Response(
            {"error": str(exc), "code": exc.__class__.__name__},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # 2. Django ValidationError → 400
    if isinstance(exc, DjangoValidationError):
        if hasattr(exc, "message_dict"):
            detail = exc.message_dict
        else:
            detail = {"error": exc.messages}
        return Response(detail, status=status.HTTP_400_BAD_REQUEST)

    # 3. IntegrityError → 409
    if isinstance(exc, IntegrityError):
        return Response(
            {"error": "Conflit d'intégrité en base.", "code": "integrity_error"},
            status=status.HTTP_409_CONFLICT,
        )

    # 4. Fallback DRF
    return exception_handler(exc, context)