"""Diagnostica la lectura de un secreto de AWS Secrets Manager, paso a paso.

Dice exactamente en qué eslabón se rompe, en vez de un error genérico.
    python manage.py verificar_secreto
"""
import json
import os

from django.conf import settings
from django.core.management.base import BaseCommand

OCULTAR = {"password", "masterpassword", "secret", "token"}


class Command(BaseCommand):
    help = "Comprueba si se puede leer DB_SECRET_ARN desde AWS Secrets Manager."

    def add_arguments(self, parser):
        parser.add_argument("--arn", help="Secreto a probar (por defecto, DB_SECRET_ARN del entorno).")

    def ok(self, texto):
        self.stdout.write(self.style.SUCCESS(f"  [ok]    {texto}"))

    def mal(self, texto):
        self.stdout.write(self.style.ERROR(f"  [falla] {texto}"))

    def info(self, texto):
        self.stdout.write(f"          {texto}")

    def handle(self, *args, **opciones):
        self.stdout.write(self.style.MIGRATE_HEADING("Diagnóstico de Secrets Manager"))

        # 1. ¿Hay ARN?
        arn = opciones.get("arn") or os.getenv("DB_SECRET_ARN", "").strip()
        if not arn:
            self.mal("No hay DB_SECRET_ARN definido.")
            self.info("En desarrollo local esto es lo normal: se usan DB_USER y DB_PASSWORD.")
            self.info("Este comando solo tiene sentido en la EC2, o pasando --arn.")
            return
        self.ok(f"ARN definido: {arn}")
        if not arn.startswith("arn:aws:secretsmanager:"):
            self.info("Aviso: no parece un ARN completo. También se acepta el nombre del secreto.")

        # 2. ¿boto3 instalado?
        try:
            import boto3
            from botocore.exceptions import ClientError, NoCredentialsError
        except ImportError:
            self.mal("boto3 no está instalado.")
            self.info("Solución: pip install -r requirements.txt")
            return
        self.ok(f"boto3 {boto3.__version__} instalado")

        # 3. ¿Región?
        region = (
            os.getenv("AWS_REGION")
            or os.getenv("AWS_DEFAULT_REGION")
            or (arn.split(":")[3] if arn.startswith("arn:") and len(arn.split(":")) > 3 else "")
            or "us-east-1"
        )
        self.ok(f"Región: {region}")

        # 4. ¿Credenciales?
        sesion = boto3.session.Session(region_name=region)
        credenciales = sesion.get_credentials()
        if not credenciales:
            self.mal("boto3 no encontró credenciales de AWS.")
            self.info("En la EC2: falta adjuntar el perfil de instancia (LabRole).")
            self.info("  Consola EC2 -> la instancia -> Actions -> Security ->")
            self.info("  Modify IAM role -> LabInstanceProfile")
            self.info("En tu PC: esto es lo esperado. No hace falta arreglarlo.")
            return
        congeladas = credenciales.get_frozen_credentials()
        self.ok(f"Credenciales encontradas (método: {credenciales.method})")
        self.info(f"access key id: {congeladas.access_key[:4]}...{congeladas.access_key[-4:]}")
        if credenciales.method == "iam-role":
            self.info("Vienen del perfil de instancia: es lo correcto en la EC2.")

        # 5. ¿Identidad?
        try:
            identidad = sesion.client("sts").get_caller_identity()
            self.ok(f"Identidad: {identidad['Arn']}")
        except Exception as e:
            self.info(f"No se pudo consultar STS ({type(e).__name__}); seguimos igual.")

        # 6. ¿Se puede leer el secreto?
        try:
            respuesta = sesion.client("secretsmanager").get_secret_value(SecretId=arn)
        except NoCredentialsError:
            self.mal("Las credenciales no son válidas.")
            return
        except ClientError as e:
            codigo = e.response.get("Error", {}).get("Code", "?")
            self.mal(f"Secrets Manager rechazó la lectura: {codigo}")
            ayuda = {
                "AccessDeniedException":
                    "El rol no tiene permiso secretsmanager:GetSecretValue sobre este secreto.",
                "ResourceNotFoundException":
                    "El ARN no existe en esta región. Revisa que la región coincida.",
                "InvalidRequestException":
                    "El secreto puede estar marcado para borrado.",
                "DecryptionFailure":
                    "No se pudo descifrar con la clave KMS: falta permiso kms:Decrypt.",
                "ExpiredTokenException":
                    "Las credenciales del laboratorio caducaron. Reinicia la sesión del lab.",
            }.get(codigo)
            if ayuda:
                self.info(ayuda)
            self.info(f"Mensaje de AWS: {e.response.get('Error', {}).get('Message', '')}")
            return
        except Exception as e:
            self.mal(f"Error inesperado: {type(e).__name__}: {e}")
            return

        self.ok("Secreto leído correctamente")

        # 7. ¿Tiene la forma esperada?
        cadena = respuesta.get("SecretString")
        if not cadena:
            self.mal("El secreto no tiene SecretString (¿es binario?).")
            return
        try:
            datos = json.loads(cadena)
        except json.JSONDecodeError:
            self.mal("El contenido del secreto no es JSON.")
            self.info("Un secreto de RDS debe traer al menos 'username' y 'password'.")
            return

        self.stdout.write("")
        self.stdout.write(self.style.MIGRATE_HEADING("Contenido del secreto"))
        for clave, valor in sorted(datos.items()):
            if clave.lower() in OCULTAR:
                self.info(f"{clave}: (oculto, {len(str(valor))} caracteres)")
            else:
                self.info(f"{clave}: {valor}")

        faltan = [c for c in ("username", "password") if not datos.get(c)]
        self.stdout.write("")
        if faltan:
            self.mal(f"Faltan claves necesarias: {', '.join(faltan)}")
        else:
            self.ok("El secreto trae username y password: Django puede usarlo.")
            origen = getattr(settings, "DB_CREDENCIALES_DESDE", "")
            if "Secrets Manager" in origen:
                self.ok("settings.py ya está tomando las credenciales de aquí.")
            else:
                self.info(f"Nota: settings.py está usando otro origen ({origen}).")
                self.info("Suele ser porque DB_SECRET_ARN no estaba definido al arrancar el proceso.")
