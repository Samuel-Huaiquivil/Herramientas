#!/usr/bin/env bash
# Reapunta la integración de API Gateway a la IP pública actual de esta EC2.
#
#   bash deploy/actualizar_integracion.sh <api-id>
#
# Para qué: la integración HTTP_PROXY guarda una URL fija. Cuando el
# laboratorio apaga la instancia, la IP pública cambia y API Gateway sigue
# apuntando a la vieja, devolviendo 503. Esto lo corrige sin entrar a la consola.
#
# Solo hace falta si NO pudiste asignar una Elastic IP. Con Elastic IP la URL
# no cambia nunca y este script es innecesario.
#
# Usa las credenciales del perfil de instancia (LabRole). Si el rol no tiene
# permisos de apigateway, falla y hay que actualizarlo a mano en la consola.
set -euo pipefail

API_ID="${1:-}"
if [ -z "$API_ID" ]; then
    echo "Uso: bash deploy/actualizar_integracion.sh <api-id>" >&2
    echo "El api-id sale de la consola de API Gateway o de:" >&2
    echo "  aws apigatewayv2 get-apis --query 'Items[].[ApiId,Name]' --output table" >&2
    exit 1
fi

command -v aws >/dev/null || { echo "Falta la AWS CLI: sudo apt install -y awscli" >&2; exit 1; }

METADATOS="http://169.254.169.254/latest"
TOKEN=$(curl -sf -m 3 -X PUT "$METADATOS/api/token" \
    -H "X-aws-ec2-metadata-token-ttl-seconds: 300")
IP=$(curl -sf -m 3 -H "X-aws-ec2-metadata-token: $TOKEN" "$METADATOS/meta-data/public-ipv4")

if [ -z "$IP" ]; then
    echo "No se pudo leer la IP pública de los metadatos." >&2
    exit 1
fi

echo "IP pública actual: $IP"

INTEGRACION_ID=$(aws apigatewayv2 get-integrations --api-id "$API_ID" \
    --query 'Items[0].IntegrationId' --output text)

if [ -z "$INTEGRACION_ID" ] || [ "$INTEGRACION_ID" = "None" ]; then
    echo "La API $API_ID no tiene integraciones." >&2
    exit 1
fi

NUEVA_URI="http://$IP/{proxy}"
echo "Integración $INTEGRACION_ID -> $NUEVA_URI"

aws apigatewayv2 update-integration \
    --api-id "$API_ID" \
    --integration-id "$INTEGRACION_ID" \
    --integration-uri "$NUEVA_URI" \
    --query 'IntegrationUri' --output text

echo "Listo. Comprueba con:"
echo "  curl -s https://$API_ID.execute-api.us-east-1.amazonaws.com/salud/"
