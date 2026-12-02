"""Pruebas de la API REST: autenticación JWT, autorización y códigos HTTP.

Evidencia automatizable de las Actividades 1 y 3.
    python manage.py test inventario.tests_api -v 2
"""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Permission
from django.test import TestCase

from .models import Activo, Obra, Prestamo, Subcontratista

RUT_VALIDO = "12.345.678-5"
FIRMA = "data:image/png;base64,iVBORw0KGgo="


def permisos(*codenames):
    return Permission.objects.filter(content_type__app_label="inventario", codename__in=codenames)


class BaseAPI(TestCase):
    def crear_usuario(self, nombre, clave="ClaveLarga123", *codenames):
        usuario = get_user_model().objects.create_user(nombre, password=clave)
        if codenames:
            usuario.user_permissions.set(permisos(*codenames))
        return usuario

    def token(self, nombre, clave="ClaveLarga123"):
        r = self.client.post(
            "/api/token/", {"username": nombre, "password": clave}, content_type="application/json"
        )
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("access", r.json())
        self.assertIn("refresh", r.json())
        return r.json()["access"]

    def get(self, url, token=None):
        cabeceras = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
        return self.client.get(url, **cabeceras)

    def enviar(self, metodo, url, token, datos=None):
        return getattr(self.client, metodo)(
            url,
            data=datos if datos is not None else {},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )


class AutenticacionTests(BaseAPI):
    def setUp(self):
        self.crear_usuario("lector", "ClaveLarga123", "view_activo")
        Activo.objects.create(codigo="T-1", nombre="Taladro", tarifa_diaria=Decimal("10000"))

    def test_sin_credenciales_devuelve_401(self):
        self.assertEqual(self.get("/api/activos/").status_code, 401)

    def test_token_invalido_devuelve_401(self):
        self.assertEqual(self.get("/api/activos/", "esto.no.es.un.jwt").status_code, 401)

    def test_con_jwt_valido_devuelve_200(self):
        r = self.get("/api/activos/", self.token("lector"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["count"], 1)
        self.assertEqual(r["Content-Type"], "application/json")

    def test_refresh_entrega_nuevo_access(self):
        r = self.client.post(
            "/api/token/",
            {"username": "lector", "password": "ClaveLarga123"},
            content_type="application/json",
        )
        refresh = r.json()["refresh"]
        r2 = self.client.post("/api/token/refresh/", {"refresh": refresh}, content_type="application/json")
        self.assertEqual(r2.status_code, 200)
        self.assertIn("access", r2.json())

    def test_token_revocado_no_sirve(self):
        """Tras el logout, el refresh queda en la lista negra."""
        r = self.client.post(
            "/api/token/",
            {"username": "lector", "password": "ClaveLarga123"},
            content_type="application/json",
        )
        acceso, refresh = r.json()["access"], r.json()["refresh"]
        salida = self.client.post(
            "/api/token/logout/",
            {"refresh": refresh},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {acceso}",
        )
        self.assertEqual(salida.status_code, 204)
        reuso = self.client.post("/api/token/refresh/", {"refresh": refresh}, content_type="application/json")
        self.assertEqual(reuso.status_code, 401)


class AutorizacionTests(BaseAPI):
    def setUp(self):
        self.crear_usuario("consulta", "ClaveLarga123", "view_activo", "view_subcontratista")
        self.crear_usuario("bodega", "ClaveLarga123", "view_activo", "change_activo")
        Activo.objects.create(codigo="T-1", nombre="Taladro", tarifa_diaria=Decimal("10000"))

    def test_lectura_permitida_escritura_prohibida(self):
        token = self.token("consulta")
        self.assertEqual(self.get("/api/activos/", token).status_code, 200)
        r = self.enviar("post", "/api/activos/", token, {"codigo": "T-9", "nombre": "Sierra"})
        self.assertEqual(r.status_code, 403)

    def test_patch_con_permiso_modifica_la_base(self):
        activo = Activo.objects.get(codigo="T-1")
        r = self.enviar("patch", f"/api/activos/{activo.pk}/", self.token("bodega"), {"tarifa_diaria": "25000"})
        self.assertEqual(r.status_code, 200)
        activo.refresh_from_db()
        self.assertEqual(activo.tarifa_diaria, Decimal("25000"))

    def test_sin_permiso_de_lectura_403(self):
        self.crear_usuario("nadie")
        self.assertEqual(self.get("/api/activos/", self.token("nadie")).status_code, 403)


class CrudTests(BaseAPI):
    def setUp(self):
        self.usuario = self.crear_usuario(
            "admin_api",
            "ClaveLarga123",
            "view_subcontratista", "add_subcontratista", "change_subcontratista", "delete_subcontratista",
            "view_activo", "delete_activo", "view_obra", "add_obra",
        )
        self.jwt = self.token("admin_api")

    def test_ciclo_completo_crud(self):
        crear = self.enviar("post", "/api/subcontratistas/", self.jwt, {"nombre": "Constructora Sur", "rut": RUT_VALIDO})
        self.assertEqual(crear.status_code, 201, crear.content)
        pk = crear.json()["id"]

        self.assertEqual(self.get(f"/api/subcontratistas/{pk}/", self.jwt).status_code, 200)

        reemplazo = self.enviar("put", f"/api/subcontratistas/{pk}/", self.jwt, {"nombre": "Constructora Norte", "rut": RUT_VALIDO, "contacto": "jefe@obra.cl"})
        self.assertEqual(reemplazo.status_code, 200)

        parcial = self.enviar("patch", f"/api/subcontratistas/{pk}/", self.jwt, {"contacto": "nuevo@obra.cl"})
        self.assertEqual(parcial.status_code, 200)
        self.assertEqual(parcial.json()["contacto"], "nuevo@obra.cl")

        borrar = self.enviar("delete", f"/api/subcontratistas/{pk}/", self.jwt)
        self.assertEqual(borrar.status_code, 204)
        self.assertFalse(Subcontratista.objects.filter(pk=pk).exists())

    def test_borrar_con_dependencias_devuelve_409(self):
        sub = Subcontratista.objects.create(nombre="Con prestamos")
        obra = Obra.objects.create(nombre="Obra Uno")
        activo = Activo.objects.create(codigo="T-2", nombre="Compresor", tarifa_diaria=Decimal("5000"))
        Prestamo.objects.create(
            activo=activo, subcontratista=sub, obra=obra, responsable_obra="Juan",
            entregado_por=self.usuario, firma_entrega=FIRMA, tarifa_diaria=activo.tarifa_diaria,
        )
        r = self.enviar("delete", f"/api/subcontratistas/{sub.pk}/", self.jwt)
        self.assertEqual(r.status_code, 409, r.content)
        self.assertIn("detail", r.json())

    def test_rut_invalido_devuelve_400(self):
        r = self.enviar("post", "/api/subcontratistas/", self.jwt, {"nombre": "Mal RUT", "rut": "12345678-9"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("rut", r.json())

    def test_rut_se_normaliza(self):
        r = self.enviar("post", "/api/subcontratistas/", self.jwt, {"nombre": "Formato Raro", "rut": "12.345.678-5"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["rut"], "12345678-5")

    def test_nombre_corto_devuelve_400(self):
        r = self.enviar("post", "/api/subcontratistas/", self.jwt, {"nombre": "ab"})
        self.assertEqual(r.status_code, 400)

    def test_activo_no_acepta_delete(self):
        # El usuario tiene delete_activo: así el 405 prueba que el método está
        # deshabilitado y no que falte el permiso (eso daría 403).
        activo = Activo.objects.create(codigo="T-3", nombre="Esmeril", tarifa_diaria=Decimal("1000"))
        r = self.enviar("delete", f"/api/activos/{activo.pk}/", self.jwt)
        self.assertEqual(r.status_code, 405)


class HashingTests(TestCase):
    """Actividad 3: la contraseña nunca se almacena en texto plano."""

    CLAVE = "ClaveDePrueba123"

    def test_no_se_guarda_en_texto_plano(self):
        usuario = get_user_model().objects.create_user("samuel", password=self.CLAVE)
        self.assertNotIn(self.CLAVE, usuario.password)
        self.assertNotEqual(usuario.password, self.CLAVE)

    def test_usa_argon2(self):
        usuario = get_user_model().objects.create_user("samuel2", password=self.CLAVE)
        self.assertTrue(usuario.password.startswith("argon2$"), usuario.password)

    def test_hash_verificable_pero_irreversible(self):
        usuario = get_user_model().objects.create_user("samuel3", password=self.CLAVE)
        self.assertTrue(usuario.check_password(self.CLAVE))
        self.assertFalse(usuario.check_password("otraclave"))

    def test_el_salt_hace_distintos_dos_hashes_iguales(self):
        self.assertNotEqual(make_password(self.CLAVE), make_password(self.CLAVE))
