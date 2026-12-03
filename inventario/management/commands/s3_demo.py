"""Evidencia de la Actividad 6: el bucket está cifrado, es privado y la
aplicación accede por URL prefirmada.

    python manage.py s3_demo

Sube un archivo usando el almacenamiento de Django (no boto3 directo, para que
quede demostrado el camino real de la aplicación), y luego comprueba:
  - que el objeto quedó cifrado en reposo,
  - que la URL sin firmar es rechazada,
  - que la URL prefirmada sí funciona,
  - el estado de Block Public Access y del versionado del bucket.
"""
import urllib.error
import urllib.request
from datetime import datetime

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Demuestra el almacenamiento en S3: cifrado, acceso privado y URL prefirmada."

    def add_arguments(self, parser):
        parser.add_argument("--conservar", action="store_true", help="No borrar el archivo de prueba.")

    def titulo(self, texto):
        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING(texto))

    def ok(self, texto):
        self.stdout.write(self.style.SUCCESS(f"  [ok]    {texto}"))

    def mal(self, texto):
        self.stdout.write(self.style.ERROR(f"  [falla] {texto}"))

    def info(self, texto):
        self.stdout.write(f"          {texto}")

    def codigo_http(self, url):
        """Devuelve el código de respuesta de un GET, sin lanzar excepción."""
        peticion = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(peticion, timeout=15) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
        except Exception as e:
            return f"sin respuesta ({type(e).__name__})"

    def handle(self, *args, **opciones):
        bucket = getattr(settings, "AWS_STORAGE_BUCKET_NAME", "")
        if not bucket:
            raise CommandError(
                "AWS_STORAGE_BUCKET_NAME no está definido.\n"
                "  Este comando solo funciona en la EC2, con el bucket configurado en el .env."
            )

        self.titulo("1. Configuración")
        self.info(f"bucket            : {bucket}")
        self.info(f"almacenamiento    : {getattr(settings, 'ALMACENAMIENTO', '?')}")
        config = settings.STORAGES
        opciones_static = config.get("staticfiles", {}).get("OPTIONS", {})
        opciones_default = config.get("default", {}).get("OPTIONS", {})
        self.info(f"caducidad de URLs : {opciones_static.get('querystring_expire', '?')} s")
        self.info(f"prefijo estáticos : {opciones_static.get('location', '')}/")
        self.info(f"prefijo subidas   : {opciones_default.get('location', '')}/")

        # --- 2. Subir usando el almacenamiento de Django ---
        self.titulo("2. Guardar un archivo desde la aplicación")
        marca = datetime.now().strftime("%Y%m%d-%H%M%S")
        nombre = f"pruebas/evidencia-{marca}.txt"
        contenido = (
            f"Evidencia de la Actividad 6\n"
            f"Generado: {datetime.now().isoformat(timespec='seconds')}\n"
            f"Bucket: {bucket}\n"
        )
        try:
            ruta = default_storage.save(nombre, ContentFile(contenido.encode("utf-8")))
        except Exception as e:
            self.mal(f"No se pudo guardar: {type(e).__name__}: {e}")
            self.info("Si dice AccessDenied, al rol le falta s3:PutObject sobre el bucket.")
            return
        self.ok(f"Guardado como: {ruta}")
        self.info(f"tamaño: {default_storage.size(ruta)} bytes")

        prefijo = opciones_default.get("location", "").strip("/")
        clave = f"{prefijo}/{ruta}" if prefijo else ruta

        # --- 3. Cliente boto3 para inspeccionar ---
        try:
            import boto3
            from botocore.exceptions import ClientError
        except ImportError:
            self.mal("boto3 no está instalado.")
            return
        region = opciones_static.get("region_name") or "us-east-1"
        s3 = boto3.client("s3", region_name=region)

        self.titulo("3. Cifrado en reposo del objeto")
        try:
            cabecera = s3.head_object(Bucket=bucket, Key=clave)
            cifrado = cabecera.get("ServerSideEncryption")
            if cifrado:
                self.ok(f"ServerSideEncryption: {cifrado}")
                self.info("AES256 = SSE-S3 · aws:kms = SSE-KMS")
                if cabecera.get("SSEKMSKeyId"):
                    self.info(f"clave KMS: {cabecera['SSEKMSKeyId']}")
            else:
                self.mal("El objeto NO declara cifrado en reposo.")
                self.info("Activa el cifrado por defecto del bucket y vuelve a subirlo.")
        except ClientError as e:
            self.mal(f"head_object falló: {e.response.get('Error', {}).get('Code')}")

        self.titulo("4. El bucket es privado")
        url_sin_firmar = f"https://{bucket}.s3.{region}.amazonaws.com/{clave}"
        codigo = self.codigo_http(url_sin_firmar)
        if codigo == 403:
            self.ok(f"URL sin firmar -> HTTP {codigo} (acceso denegado, como debe ser)")
        elif codigo == 200:
            self.mal("URL sin firmar -> HTTP 200: el objeto ES PÚBLICO. Revisa Block Public Access.")
        else:
            self.info(f"URL sin firmar -> {codigo}")
        self.info(url_sin_firmar)

        self.titulo("5. La URL prefirmada sí funciona")
        url_firmada = default_storage.url(ruta)
        codigo = self.codigo_http(url_firmada)
        if codigo == 200:
            self.ok(f"URL prefirmada -> HTTP {codigo}")
        else:
            self.mal(f"URL prefirmada -> {codigo}")
        self.info("Pégala en el navegador para la captura (caduca pronto):")
        self.stdout.write(f"          {url_firmada}")

        self.titulo("6. Configuración de seguridad del bucket")
        try:
            bloqueo = s3.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"]
            todas = all(bloqueo.values())
            estilo = self.ok if todas else self.mal
            estilo(f"Block Public Access: {'las 4 opciones activas' if todas else 'INCOMPLETO'}")
            for nombre_opcion, valor in bloqueo.items():
                self.info(f"{nombre_opcion}: {valor}")
        except ClientError as e:
            self.info(f"No se pudo leer Block Public Access: {e.response.get('Error', {}).get('Code')}")

        try:
            reglas = s3.get_bucket_encryption(Bucket=bucket)
            regla = reglas["ServerSideEncryptionConfiguration"]["Rules"][0]
            por_defecto = regla["ApplyServerSideEncryptionByDefault"]
            self.ok(f"Cifrado por defecto: {por_defecto.get('SSEAlgorithm')}")
            self.info(f"Bucket key habilitada: {regla.get('BucketKeyEnabled', False)}")
        except ClientError as e:
            self.info(f"No se pudo leer el cifrado por defecto: {e.response.get('Error', {}).get('Code')}")

        try:
            versionado = s3.get_bucket_versioning(Bucket=bucket).get("Status", "Disabled")
            self.info(f"Versionado: {versionado}")
            if versionado != "Enabled":
                self.info("Sin versionado, sobrescribir o borrar un objeto es irreversible.")
        except ClientError as e:
            self.info(f"No se pudo leer el versionado: {e.response.get('Error', {}).get('Code')}")

        # --- 7. Limpieza ---
        self.titulo("7. Limpieza")
        if opciones["conservar"]:
            self.info(f"Se conserva {ruta} (pediste --conservar).")
        else:
            try:
                default_storage.delete(ruta)
                self.ok(f"Archivo de prueba borrado: {ruta}")
            except Exception as e:
                self.info(f"No se pudo borrar ({type(e).__name__}); bórralo desde la consola.")

        self.stdout.write("")
        self.stdout.write(
            "  Las tres capas son independientes: el CIFRADO protege los datos en disco,\n"
            "  el CONTROL DE ACCESO decide quién puede pedirlos, y el VERSIONADO permite\n"
            "  recuperar una versión anterior. Ninguna sustituye a las otras."
        )
