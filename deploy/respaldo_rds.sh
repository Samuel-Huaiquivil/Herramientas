#!/usr/bin/env bash
# Snapshot manual de la instancia RDS, con limpieza de los antiguos.
#
#   bash deploy/respaldo_rds.sh herramientas-db [cuantos-conservar]
#
# Usa las credenciales del perfil de instancia (LabRole). No lleva claves.
set -euo pipefail

INSTANCIA="${1:-herramientas-db}"
CONSERVAR="${2:-4}"
PREFIJO="${INSTANCIA}-manual"

command -v aws >/dev/null || { echo "Falta la AWS CLI." >&2; exit 1; }

REGION="${AWS_REGION:-us-east-1}"
export AWS_DEFAULT_REGION="$REGION"

# El identificador debe empezar con letra y llevar solo letras, dígitos y
# guiones, sin guiones consecutivos.
MARCA=$(date -u +%Y%m%d-%H%M%S)
NOMBRE="${PREFIJO}-${MARCA}"

if ! estado=$(aws rds describe-db-instances \
    --db-instance-identifier "$INSTANCIA" \
    --query 'DBInstances[0].DBInstanceStatus' --output text 2>&1); then
    # $estado contiene aquí el mensaje de error real de la AWS CLI
    echo "Error al consultar la instancia '$INSTANCIA' en $REGION:" >&2
    echo "$estado" >&2
    exit 1
fi

if [ "$estado" != "available" ]; then
    # Caso real en el laboratorio: la sesión caducó y detuvo la instancia.
    echo "La instancia está en estado '$estado', no 'available'." >&2
    echo "No se puede crear un snapshot ahora. Se reintentará en el próximo ciclo." >&2
    exit 0
fi

echo "Creando snapshot: $NOMBRE"
aws rds create-db-snapshot \
    --db-instance-identifier "$INSTANCIA" \
    --db-snapshot-identifier "$NOMBRE" \
    --query 'DBSnapshot.[DBSnapshotIdentifier,Status,Encrypted]' --output text

echo "Lanzado. El snapshot queda en 'creating' unos minutos."
echo "El cifrado se hereda de la instancia: si la base está cifrada, el snapshot también."

# --- Limpieza: conservar solo los N más recientes de los MANUALES propios ---
# Los automáticos los gestiona RDS por su período de retención; no se tocan.
echo
echo "Conservando los $CONSERVAR snapshots manuales más recientes..."
mapfile -t ANTIGUOS < <(
    aws rds describe-db-snapshots \
        --db-instance-identifier "$INSTANCIA" \
        --snapshot-type manual \
        --query "sort_by(DBSnapshots[?starts_with(DBSnapshotIdentifier, \`${PREFIJO}\`)], &SnapshotCreateTime)[].DBSnapshotIdentifier" \
        --output text 2>/dev/null | tr '\t' '\n' | head -n -"$CONSERVAR"
)

if [ "${#ANTIGUOS[@]}" -eq 0 ]; then
    echo "  Nada que borrar."
else
    for s in "${ANTIGUOS[@]}"; do
        [ -z "$s" ] && continue
        echo "  Borrando $s"
        aws rds delete-db-snapshot --db-snapshot-identifier "$s" --query 'DBSnapshot.DBSnapshotIdentifier' --output text || \
            echo "  No se pudo borrar $s (puede estar aún en creación)."
    done
fi
