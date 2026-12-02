"""Validadores reutilizables (usados por serializers y formularios)."""
import re

from django.core.exceptions import ValidationError


def digito_verificador(cuerpo: str) -> str:
    """Calcula el dígito verificador de un RUT chileno (módulo 11)."""
    suma = 0
    multiplicador = 2
    for digito in reversed(cuerpo):
        suma += int(digito) * multiplicador
        multiplicador = 2 if multiplicador == 7 else multiplicador + 1
    resto = 11 - (suma % 11)
    if resto == 11:
        return "0"
    if resto == 10:
        return "K"
    return str(resto)


def validar_rut(valor: str) -> None:
    """Acepta formatos 12345678-5, 12.345.678-5 o 123456785. Vacío se considera válido."""
    if not valor:
        return
    limpio = re.sub(r"[.\s]", "", valor).upper()
    if not re.fullmatch(r"\d{7,8}-?[\dK]", limpio):
        raise ValidationError("El RUT debe tener entre 7 y 8 dígitos más el verificador (ej: 12345678-5).")
    limpio = limpio.replace("-", "")
    cuerpo, verificador = limpio[:-1], limpio[-1]
    if digito_verificador(cuerpo) != verificador:
        raise ValidationError("El dígito verificador del RUT no es correcto.")
