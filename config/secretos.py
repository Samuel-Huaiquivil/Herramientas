"""Lectura de credenciales desde AWS Secrets Manager.

En la EC2 no hacen falta claves de acceso: boto3 toma las credenciales del
perfil de instancia (el LabRole del laboratorio). Así la contraseña de la base
no vive en ningún archivo del servidor.
"""
import json
import os
from functools import lru_cache


class ErrorSecreto(RuntimeError):
    """No se pudo leer o interpretar el secreto."""


@lru_cache(maxsize=4)
def leer_secreto(identificador, region=None):
    """Devuelve el contenido JSON de un secreto. Cacheado por proceso.

    `identificador` puede ser el nombre o el ARN completo del secreto.
    Ojo: el caché vive mientras viva el proceso. Si el secreto rota, hay que
    reiniciar gunicorn para que tome la contraseña nueva.
    """
    try:
        import boto3
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError as e:  # pragma: no cover
        raise ErrorSecreto(
            "boto3 no está instalado: agrégalo con 'pip install -r requirements.txt'."
        ) from e

    region = region or os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "us-east-1"
    try:
        cliente = boto3.client("secretsmanager", region_name=region)
        respuesta = cliente.get_secret_value(SecretId=identificador)
    except (BotoCoreError, ClientError) as e:
        raise ErrorSecreto(f"No se pudo leer el secreto '{identificador}': {e}") from e

    cadena = respuesta.get("SecretString")
    if not cadena:
        raise ErrorSecreto(f"El secreto '{identificador}' no tiene SecretString.")
    try:
        datos = json.loads(cadena)
    except json.JSONDecodeError as e:
        raise ErrorSecreto(f"El secreto '{identificador}' no contiene JSON válido.") from e
    if not isinstance(datos, dict):
        raise ErrorSecreto(f"El secreto '{identificador}' no es un objeto JSON.")
    return datos
