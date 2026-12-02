"""Evidencia práctica de la Actividad 3: las contraseñas no se guardan en texto plano."""
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, identify_hasher, make_password
from django.core.management.base import BaseCommand
from django.db import connection

USUARIO_DEMO = "_demo_hash"
CLAVE_DEMO = "ClaveDePrueba123"


class Command(BaseCommand):
    help = (
        "Demuestra cómo Django almacena las contraseñas: muestra el hash guardado, "
        "lo descompone y comprueba que la contraseña en texto plano no está en la base de datos."
    )

    def add_arguments(self, parser):
        parser.add_argument("--usuario", help="Inspecciona un usuario existente (solo lectura).")
        parser.add_argument("--clave", help="Contraseña a verificar contra el hash del usuario indicado.")

    def titulo(self, texto):
        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING(texto))

    def desglosar(self, guardado):
        """Un hash de Django tiene la forma algoritmo$parametros$salt$hash."""
        partes = guardado.split("$")
        self.stdout.write(f"  valor completo : {guardado}")
        self.stdout.write(f"  longitud       : {len(guardado)} caracteres")
        self.stdout.write(f"  algoritmo      : {partes[0]}")
        if len(partes) >= 4:
            self.stdout.write(f"  parámetros     : {'$'.join(partes[1:-2])}")
            self.stdout.write(f"  salt           : {partes[-2]}")
            self.stdout.write(f"  hash           : {partes[-1]}")
        try:
            hasher = identify_hasher(guardado)
            self.stdout.write(f"  hasher Django  : {hasher.__class__.__name__}")
        except ValueError:
            self.stdout.write(self.style.WARNING("  no se reconoce el formato del hash"))

    def handle(self, *args, **opciones):
        Usuario = get_user_model()

        if opciones["usuario"]:
            usuario = Usuario.objects.filter(username=opciones["usuario"]).first()
            if not usuario:
                self.stderr.write(f"No existe el usuario '{opciones['usuario']}'.")
                return
            self.titulo(f"1. Contraseña almacenada del usuario '{usuario.username}'")
            self.desglosar(usuario.password)
            if opciones["clave"]:
                self.titulo("2. Verificación")
                correcta = usuario.check_password(opciones["clave"])
                estilo = self.style.SUCCESS if correcta else self.style.ERROR
                self.stdout.write(estilo(f"  check_password('{opciones['clave']}') -> {correcta}"))
            return

        # --- Demostración completa con un usuario temporal ---
        Usuario.objects.filter(username=USUARIO_DEMO).delete()
        usuario = Usuario.objects.create_user(USUARIO_DEMO, password=CLAVE_DEMO)
        try:
            self.titulo(f"1. Usuario temporal creado con la contraseña '{CLAVE_DEMO}'")
            self.desglosar(usuario.password)

            self.titulo("2. Lo que hay realmente en PostgreSQL (consulta SQL directa)")
            with connection.cursor() as cur:
                cur.execute("SELECT password FROM auth_user WHERE username = %s", [USUARIO_DEMO])
                en_bd = cur.fetchone()[0]
                self.stdout.write(f"  auth_user.password = {en_bd}")
                cur.execute(
                    "SELECT COUNT(*) FROM auth_user WHERE password LIKE %s", [f"%{CLAVE_DEMO}%"]
                )
                coincidencias = cur.fetchone()[0]
            estilo = self.style.SUCCESS if coincidencias == 0 else self.style.ERROR
            self.stdout.write(
                estilo(f"  filas que contienen la contraseña en texto plano: {coincidencias}")
            )

            self.titulo("3. El hash es irreversible pero verificable")
            self.stdout.write(f"  check_password('{CLAVE_DEMO}')   -> {check_password(CLAVE_DEMO, en_bd)}")
            self.stdout.write(f"  check_password('claveincorrecta') -> {check_password('claveincorrecta', en_bd)}")

            self.titulo("4. Para qué sirve el salt: misma contraseña, hashes distintos")
            a = make_password(CLAVE_DEMO)
            b = make_password(CLAVE_DEMO)
            self.stdout.write(f"  hash A: {a}")
            self.stdout.write(f"  hash B: {b}")
            self.stdout.write(
                self.style.SUCCESS(f"  ¿son iguales? {a == b}  (deben ser distintos: el salt es aleatorio)")
            )
            self.stdout.write(
                "  Consecuencia: una tabla precalculada (rainbow table) no sirve, y dos"
            )
            self.stdout.write("  usuarios con la misma contraseña no se delatan entre sí.")
        finally:
            Usuario.objects.filter(username=USUARIO_DEMO).delete()
            self.stdout.write("")
            self.stdout.write(self.style.WARNING("Usuario temporal eliminado."))
