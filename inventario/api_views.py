from django.db.models import Q
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from . import servicios
from .models import Activo, ErrorNegocio, Obra, PlanMantenimiento, Prestamo, Subcontratista
from .serializers import (
    ActivoSerializer,
    DevolucionSerializer,
    EntregaSerializer,
    EstadoSerializer,
    ObraSerializer,
    PlanSerializer,
    PrestamoSerializer,
    SubcontratistaSerializer,
)

SIN_BORRAR = ["get", "post", "put", "patch", "head", "options"]


def ejecutar(funcion, **kwargs):
    try:
        return funcion(**kwargs)
    except ErrorNegocio as e:
        raise serializers.ValidationError({"detail": str(e)})


class SubcontratistaViewSet(viewsets.ModelViewSet):
    """CRUD completo: GET, POST, PUT, PATCH, DELETE.

    El DELETE es real. Si el subcontratista tiene préstamos, el on_delete=PROTECT
    del modelo lanza ProtectedError y api_errores.manejador responde 409 Conflict.
    """

    queryset = Subcontratista.objects.all()
    serializer_class = SubcontratistaSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.query_params.get("q", "").strip()
        return qs.filter(nombre__icontains=q) if q else qs


class ObraViewSet(viewsets.ModelViewSet):
    """CRUD completo: GET, POST, PUT, PATCH, DELETE (igual que Subcontratista)."""

    queryset = Obra.objects.all()
    serializer_class = ObraSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.query_params.get("q", "").strip()
        return qs.filter(nombre__icontains=q) if q else qs


class ActivoViewSet(viewsets.ModelViewSet):
    """Sin DELETE a propósito: un activo tiene historial de estados y préstamos
    asociados, así que se retira con POST /activos/{id}/estado/ -> BAJA en lugar
    de borrarse. Eso conserva la trazabilidad, que es el objetivo del sistema.
    """

    queryset = Activo.objects.all()
    serializer_class = ActivoSerializer
    http_method_names = SIN_BORRAR

    def get_queryset(self):
        qs = super().get_queryset()
        estado = self.request.query_params.get("estado")
        if estado:
            qs = qs.filter(estado=estado)
        q = self.request.query_params.get("q", "").strip()
        if q:
            qs = qs.filter(Q(codigo__icontains=q) | Q(nombre__icontains=q))
        return qs

    @action(detail=True, methods=["post"])
    def estado(self, request, pk=None):
        if not request.user.has_perm("inventario.dar_de_baja"):
            raise PermissionDenied()
        activo = self.get_object()
        s = EstadoSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        activo = ejecutar(
            servicios.cambiar_estado_manual,
            activo_id=activo.pk,
            nuevo=s.validated_data["estado"],
            usuario=request.user,
            motivo=s.validated_data["motivo"],
        )
        return Response(ActivoSerializer(activo).data)


class PrestamoViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Prestamo.objects.select_related("activo", "subcontratista", "obra")
    serializer_class = PrestamoSerializer

    @action(detail=False, methods=["post"])
    def entregar(self, request):
        s = EntregaSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        prestamo = ejecutar(servicios.entregar, usuario=request.user, **s.validated_data)
        return Response(PrestamoSerializer(prestamo).data, status=201)

    @action(detail=True, methods=["post"])
    def devolver(self, request, pk=None):
        if not request.user.has_perm("inventario.change_prestamo"):
            raise PermissionDenied()
        prestamo = self.get_object()
        s = DevolucionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        prestamo = ejecutar(servicios.devolver, prestamo=prestamo, usuario=request.user, **s.validated_data)
        return Response(PrestamoSerializer(prestamo).data)


class PlanViewSet(viewsets.ModelViewSet):
    """CRUD completo: un plan de mantenimiento sí se puede eliminar (DELETE)."""

    queryset = PlanMantenimiento.objects.select_related("activo")
    serializer_class = PlanSerializer

    @action(detail=True, methods=["post"])
    def completar(self, request, pk=None):
        if not request.user.has_perm("inventario.change_planmantenimiento"):
            raise PermissionDenied()
        plan = servicios.completar_mantenimiento(plan=self.get_object(), usuario=request.user)
        return Response(PlanSerializer(plan).data)
