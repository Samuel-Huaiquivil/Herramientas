> ## ⚠️ OBSOLETO desde la Fase 3
>
> Esta guía instala PostgreSQL **dentro de la misma EC2**, que es justo lo que
> la Actividad 5 prohíbe: pide la base separada en RDS.
>
> - Para la base de datos, usa **`AWS_RDS.md`**.
> - Los pasos 1 a 7 (sistema, swap, paquetes, usuario, gunicorn, nginx) siguen
>   sirviendo; **sáltate todo lo que instale o configure PostgreSQL local**.
> - Esta guía se reescribe completa en la Fase 3c, cuando desplegemos contra
>   RDS y S3.

# Despliegue en una sola instancia EC2 (Ubuntu 22.04/24.04)

App (Django + gunicorn + nginx) y PostgreSQL conviven en la misma máquina.
Haz los pasos en orden y no avances hasta que el anterior funcione.

## 0. En la consola de AWS (antes de conectarte)
- Instancia `t3.micro` o `t3.small`, Ubuntu LTS, par de claves propio.
- Security Group: **22** (SSH) solo desde tu IP; **80** y **443** desde cualquier lugar.
  **No abras el 5432**: la base solo escucha en localhost.
- Elastic IP (opcional): evita que la IP cambie al reiniciar. Libérala al terminar: cobra si queda sin asociar.
- Crea una alerta de presupuesto (Billing > Budgets).

## 1. Conectarte
```bash
chmod 400 tu-clave.pem
ssh -i tu-clave.pem ubuntu@IP-PUBLICA
```
Trabaja como `ubuntu` con `sudo`, nunca como root.

## 2. Actualizar el sistema
```bash
sudo apt update && sudo apt upgrade -y
sudo timedatectl set-timezone America/Santiago
sudo apt install -y unattended-upgrades      # parches de seguridad automáticos
sudo reboot                                  # si se actualizó el kernel; vuelve a conectarte
```

## 3. Swap (solo en `t3.micro`, 1 GB de RAM)
PostgreSQL + gunicorn + pip en la misma máquina pueden quedarse sin memoria.
```bash
sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h
```

## 4. Paquetes
```bash
sudo apt install -y python3-venv python3-pip postgresql nginx git
```
No uses `ufw`: el Security Group ya filtra los puertos (si lo activas sin permitir el 22, te quedas afuera).

## 5. Base de datos (local a la instancia)
```bash
sudo -u postgres psql <<'SQL'
CREATE USER herramientas WITH PASSWORD 'pon-una-clave-larga';
CREATE DATABASE herramientas OWNER herramientas;
SQL
```

## 6. Código y entorno
```bash
cd ~ && git clone <URL-de-tu-repo> herramientas && cd herramientas
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && nano .env && chmod 600 .env
```
En `.env` (producción):
```
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<python -c "import secrets; print(secrets.token_urlsafe(50))">
DJANGO_ALLOWED_HOSTS=<IP-publica-o-dominio>
DJANGO_HTTPS=False          # True cuando tengas certificado
DB_NAME=herramientas
DB_USER=herramientas
DB_PASSWORD=pon-una-clave-larga
DB_HOST=localhost
```
Si el repo no trae migraciones (`inventario/migrations/0001_initial.py`), genéralas en tu PC,
haz commit y push; en la instancia solo se ejecuta `migrate`.

## 7. Inicializar Django
```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py crear_grupos
python manage.py createsuperuser
```
No uses `crear_demo` aquí (se niega a correr con DEBUG apagado).
Entra a `/admin/`, crea usuarios y asígnales un grupo (Administrador / Bodega / Consulta).
Para que alguien entre al admin marca "Es staff".

## 8. gunicorn + nginx
```bash
sudo cp deploy/gunicorn.service /etc/systemd/system/herramientas.service
sudo systemctl daemon-reload && sudo systemctl enable --now herramientas
sudo cp deploy/nginx.conf /etc/nginx/sites-available/herramientas
sudo ln -s /etc/nginx/sites-available/herramientas /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl restart nginx
```
Ajusta `User` y rutas en el `.service` si tu usuario no es `ubuntu`.

## 9. Probar (de adentro hacia afuera)
```bash
sudo systemctl status herramientas
curl -I http://127.0.0.1:8000/login/     # gunicorn responde 200
curl -I http://localhost/login/          # nginx responde 200
```
Luego abre `http://IP-PUBLICA/login/` en el navegador.

## 10. HTTPS (cuando tengas un dominio apuntando a la instancia)
```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d tu-dominio.com
```
Luego en `.env`: `DJANGO_HTTPS=True`, `DJANGO_ALLOWED_HOSTS=tu-dominio.com`,
`DJANGO_CSRF_TRUSTED_ORIGINS=https://tu-dominio.com`, y `sudo systemctl restart herramientas`.

## 11. Mantención
- Actualizar la app tras cada `git push`: `bash deploy/actualizar.sh`
- Actualizar el sistema de vez en cuando: paso 2.
- Respaldo de la base: `pg_dump -U herramientas -h localhost herramientas > respaldo.sql`
  (descárgalo con `scp`; si quieres, saca también una snapshot del volumen EBS).

## Errores típicos
- 5432 abierto al mundo, `DEBUG=True` en producción o `.env` subido a git.
- 400 Bad Request -> falta tu host en `DJANGO_ALLOWED_HOSTS`.
- 502 Bad Gateway -> gunicorn caído: `journalctl -u herramientas -e`.
- Login que falla tras activar HTTPS -> revisa `DJANGO_CSRF_TRUSTED_ORIGINS`.
- Proceso "Killed" al instalar o arrancar -> falta memoria: crea el swap (paso 3).
- Logs de nginx: `sudo tail -f /var/log/nginx/error.log`
