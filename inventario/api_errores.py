"""Traduce excepciones de Django/negocio a respuestas HTTP con el código correcto."""
from django.db.models import ProtectedError
from django.db.utils import IntegrityError
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .models import ErrorNegocio


def manejador(exc, context):
    """EXCEPTION_HANDLER de DRF.

    Sin esto, un ProtectedError (borrar algo en uso) termina en 500. Devolvemos
    409 Conflict, que es el código que describe el conflicto de estado.
    """
    if isinstance(exc, ProtectedError):
        return Response(
            {"detail": "No se puede eliminar: hay registros que dependen de este elemento."},
            status=status.HTTP_409_CONFLICT,
        )
    if isinstance(exc, ErrorNegocio):
        return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    if isinstance(exc, IntegrityError):
        return Response(
            {"detail": "La operación viola una restricción de integridad de la base de datos."},
            status=status.HTTP_409_CONFLICT,
        )
    return exception_handler(exc, context)
