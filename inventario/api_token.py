"""Endpoints de JWT que no vienen de fábrica en simplejwt."""
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken


def _par(usuario):
    refresh = RefreshToken.for_user(usuario)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class TokenDesdeSesion(APIView):
    """Entrega un par de tokens al usuario que YA tiene sesión iniciada.

    Lo usa el frontend: la persona se autentica una vez con el login de Django
    y el JavaScript pide su token aquí, sin volver a escribir la contraseña.
    Al usar SessionAuthentication, DRF exige el token CSRF en el POST, así que
    otro sitio no puede pedir tokens en nombre del usuario.
    """

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        return Response(_par(request.user))


class CerrarSesionJWT(APIView):
    """Revoca un refresh token (lo manda a la lista negra).

    Es la respuesta a la crítica habitual de JWT: al ser autocontenido no se
    puede 'desconectar'. Con el blacklist, el refresh deja de servir, y el
    access token expira solo en 30 minutos.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        refresh = request.data.get("refresh")
        if not refresh:
            return Response({"detail": "Falta el campo 'refresh'."}, status=400)
        try:
            RefreshToken(refresh).blacklist()
        except TokenError:
            return Response({"detail": "El token ya no es válido."}, status=400)
        return Response(status=204)
