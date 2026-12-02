from django.urls import path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

from .api_token import CerrarSesionJWT, TokenDesdeSesion
from .api_views import (
    ActivoViewSet,
    ObraViewSet,
    PlanViewSet,
    PrestamoViewSet,
    SubcontratistaViewSet,
)

router = DefaultRouter()
router.register("activos", ActivoViewSet, basename="api-activo")
router.register("prestamos", PrestamoViewSet, basename="api-prestamo")
router.register("planes", PlanViewSet, basename="api-plan")
router.register("subcontratistas", SubcontratistaViewSet, basename="api-subcontratista")
router.register("obras", ObraViewSet, basename="api-obra")

urlpatterns = [
    # JWT: usuario + contraseña -> par de tokens (para curl, Postman, apps externas)
    path("token/", TokenObtainPairView.as_view(), name="api-token"),
    path("token/refresh/", TokenRefreshView.as_view(), name="api-token-refresh"),
    path("token/verify/", TokenVerifyView.as_view(), name="api-token-verify"),
    # Token para el frontend, a partir de la sesión ya iniciada
    path("token/session/", TokenDesdeSesion.as_view(), name="api-token-session"),
    path("token/logout/", CerrarSesionJWT.as_view(), name="api-token-logout"),
    *router.urls,
]
