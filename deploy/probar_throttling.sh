#!/usr/bin/env bash
# Evidencia de la Actividad 4: demostrar el límite de solicitudes.
#
#   bash deploy/probar_throttling.sh https://xxxx.execute-api.us-east-1.amazonaws.com/salud/ 30
#
# Envía todas las peticiones EN PARALELO. Un bucle secuencial de curl no sirve:
# cada petición tarda decenas de milisegundos, así que nunca superarías 2 por
# segundo y no verías ningún rechazo.
set -uo pipefail

URL="${1:-}"
TOTAL="${2:-30}"

if [ -z "$URL" ]; then
    echo "Uso: bash deploy/probar_throttling.sh <url> [cantidad]" >&2
    echo "Ejemplo: bash deploy/probar_throttling.sh https://abc123.execute-api.us-east-1.amazonaws.com/salud/ 30" >&2
    exit 1
fi

command -v curl >/dev/null || { echo "Falta curl." >&2; exit 1; }

echo "URL      : $URL"
echo "Peticiones: $TOTAL en paralelo"
echo

INICIO=$(date +%s.%N)
CODIGOS=$(seq 1 "$TOTAL" | xargs -P "$TOTAL" -I{} \
    curl -s -o /dev/null -m 20 -w "%{http_code}\n" "$URL")
FIN=$(date +%s.%N)

echo "Respuestas:"
echo "$CODIGOS" | sort | uniq -c | sort -rn | awk '{printf "  %5d x HTTP %s\n", $1, $2}'

OK=$(echo "$CODIGOS" | grep -c '^200$' || true)
LIMITADAS=$(echo "$CODIGOS" | grep -c '^429$' || true)
DURACION=$(awk -v a="$INICIO" -v b="$FIN" 'BEGIN{printf "%.2f", b-a}')

echo
echo "  aceptadas (200) : $OK"
echo "  limitadas (429) : $LIMITADAS"
echo "  duración        : ${DURACION}s"
echo

if [ "$LIMITADAS" -gt 0 ]; then
    echo "El límite está actuando: API Gateway rechazó $LIMITADAS peticiones con 429 Too Many Requests."
else
    echo "No hubo ningún 429. Revisa:"
    echo "  - que el throttling esté guardado en la etapa (rate 2, burst 5)"
    echo "  - que estés golpeando la URL de API Gateway y no la IP de la EC2"
    echo "  - que la cantidad sea suficiente (prueba con 50)"
fi

echo
echo "Nota: los límites son objetivos de throttling, no un corte exacto. Con"
echo "rate=2 y burst=5 se esperan unas 5 a 8 aceptadas, no exactamente 5."
