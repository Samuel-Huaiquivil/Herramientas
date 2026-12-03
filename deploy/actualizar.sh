#!/usr/bin/env bash
# Re-despliegue en la instancia: bash deploy/actualizar.sh
set -euo pipefail
cd /home/ubuntu/herramientas

git pull
source venv/bin/activate
pip install -r requirements.txt

# Las migraciones necesitan permisos DDL. Si usas un rol de aplicación con
# permisos reducidos (opción C de CREDENCIALES_RDS.md), descomenta la línea
# siguiente poniendo el ARN del secreto del usuario master.
# export DB_SECRET_ARN='arn:aws:secretsmanager:us-east-1:...:secret:rds!db-xxxx'

python manage.py migrate --noinput
python manage.py collectstatic --noinput    # sube a S3 si hay bucket configurado

bash deploy/actualizar_hosts.sh
sudo systemctl restart herramientas

sleep 2
python manage.py verificar_db
curl -fsS -o /dev/null -w "nginx responde: %{http_code}\n" http://127.0.0.1/salud/
echo "Despliegue listo."
