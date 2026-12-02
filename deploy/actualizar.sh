#!/usr/bin/env bash
# Re-despliegue en la instancia: bash deploy/actualizar.sh
set -euo pipefail
cd /home/ubuntu/herramientas
git pull
source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py collectstatic --noinput
sudo systemctl restart herramientas
echo "Despliegue listo."
