#!/usr/bin/env bash
# Actualiza DJANGO_ALLOWED_HOSTS en el .env con la IP y el DNS público actuales
# de la instancia, leídos de los metadatos de EC2 (IMDSv2).
#
# Para qué: la sesión del laboratorio se cierra a las 4 horas y apaga la
# instancia. Al volver a arrancar, la IP pública cambia, y Django responde
# "400 Bad Request" a todo porque el host nuevo no está en ALLOWED_HOSTS.
# Este script se ejecuta solo antes de gunicorn (ExecStartPre).
#
# Hosts fijos adicionales (por ejemplo el dominio de API Gateway) se pasan en
# DJANGO_HOSTS_EXTRA dentro del .env; se conservan en cada actualización.
set -euo pipefail

ARCHIVO="${1:-/home/ubuntu/herramientas/.env}"
METADATOS="http://169.254.169.254/latest"

if [ ! -f "$ARCHIVO" ]; then
    echo "No existe $ARCHIVO" >&2
    exit 0   # no impedir que gunicorn arranque
fi

# IMDSv2: primero un token, después las consultas con ese token.
TOKEN=$(curl -sf -m 3 -X PUT "$METADATOS/api/token" \
    -H "X-aws-ec2-metadata-token-ttl-seconds: 300" || true)
if [ -z "$TOKEN" ]; then
    echo "No se pudo obtener el token de metadatos; se deja el .env como está." >&2
    exit 0
fi

consultar() {
    curl -sf -m 3 -H "X-aws-ec2-metadata-token: $TOKEN" "$METADATOS/meta-data/$1" || true
}

IP_PUBLICA=$(consultar "public-ipv4")
DNS_PUBLICO=$(consultar "public-hostname")
IP_PRIVADA=$(consultar "local-ipv4")

# Hosts extra declarados por el usuario en el .env (no se pierden)
EXTRA=$(grep -E '^DJANGO_HOSTS_EXTRA=' "$ARCHIVO" | head -1 | cut -d= -f2- | tr -d '"' || true)

HOSTS="localhost,127.0.0.1"
for h in "$IP_PRIVADA" "$IP_PUBLICA" "$DNS_PUBLICO" "$EXTRA"; do
    [ -n "$h" ] && HOSTS="$HOSTS,$h"
done

if grep -qE '^DJANGO_ALLOWED_HOSTS=' "$ARCHIVO"; then
    sed -i "s|^DJANGO_ALLOWED_HOSTS=.*|DJANGO_ALLOWED_HOSTS=$HOSTS|" "$ARCHIVO"
else
    echo "DJANGO_ALLOWED_HOSTS=$HOSTS" >> "$ARCHIVO"
fi

echo "DJANGO_ALLOWED_HOSTS=$HOSTS"
