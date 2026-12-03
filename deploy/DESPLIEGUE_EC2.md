# Despliegue en EC2 contra RDS y S3

La aplicación (Django + gunicorn + nginx) corre en la EC2. La base de datos vive
en RDS y los archivos en S3. **En esta instancia no se instala PostgreSQL.**

Requisitos previos: `AWS_RDS.md`, `CREDENCIALES_RDS.md` y `AWS_S3.md` completados.

## 1. Lanzar la instancia

EC2 → *Launch instance*.

| Campo | Valor |
|---|---|
| Name | `herramientas-app` |
| AMI | Ubuntu Server 24.04 LTS |
| Instance type | **t3.small** |
| Key pair | el tuyo |
| Security group | *Select existing* → **`sg-herramientas-app`** |
| Storage | 20 GB gp3 |
| **Advanced details → IAM instance profile** | **`LabInstanceProfile`** |

**El perfil de instancia es el paso que se olvida y el que rompe todo.** Sin él,
boto3 no tiene credenciales: Django no puede leer el secreto de RDS ni escribir
en S3. Si ya lanzaste la instancia sin perfil, no hay que recrearla:
*Actions → Security → Modify IAM role → `LabInstanceProfile` → Update*, y
reinicia gunicorn después.

Sobre `t3.small`: con `t3.micro` (1 GB) `pip install` y tres workers de gunicorn
se quedan sin memoria. Si solo tienes micro, crea el swap del paso 3.

## 2. Conectarte

```bash
chmod 400 tu-clave.pem
ssh -i tu-clave.pem ubuntu@IP-PUBLICA
```

Verifica de inmediato que el perfil de instancia esté puesto:

```bash
TOKEN=$(curl -sX PUT "http://169.254.169.254/latest/api/token" \
  -H "X-aws-ec2-metadata-token-ttl-seconds: 300")
curl -s -H "X-aws-ec2-metadata-token: $TOKEN" \
  http://169.254.169.254/latest/meta-data/iam/security-credentials/
```

Debe imprimir `LabRole`. Si no imprime nada, falta el perfil: vuelve al paso 1.

## 3. Preparar el sistema

```bash
sudo apt update && sudo apt upgrade -y
sudo timedatectl set-timezone America/Santiago
sudo apt install -y unattended-upgrades

# Solo en t3.micro:
sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

```bash
sudo apt install -y python3-venv python3-pip nginx git postgresql-client
```

`postgresql-client` es solo el cliente `psql`, para poder inspeccionar RDS a
mano. **No instales `postgresql`**: eso levantaría un servidor local y sería
justo lo que la Actividad 5 prohíbe.

No uses `ufw`: el Security Group ya filtra los puertos, y si lo activas sin
permitir el 22 te quedas fuera de la instancia.

## 4. Traer el código

```bash
cd ~ && git clone <URL-de-tu-repo> herramientas && cd herramientas
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```

> **Los scripts y el bit de ejecución.** Git en Windows no guarda el permiso
> de ejecución, así que los `.sh` llegan a la EC2 sin él. No hace falta
> `chmod` cada vez: **invócalos con `bash`**, que lee el archivo y no necesita
> ese permiso.
>
> ```bash
> bash deploy/actualizar.sh          # en vez de ./deploy/actualizar.sh
> ```
>
> Y para dejarlo resuelto de raíz, una sola vez en tu PC:
>
> ```powershell
> git update-index --chmod=+x deploy/actualizar.sh
> git update-index --chmod=+x deploy/actualizar_hosts.sh
> git commit -m "Marcar los scripts de despliegue como ejecutables"
> git push
> ```
>
> Eso graba el modo `100755` en el árbol de git, independiente del sistema de
> archivos, y desde el siguiente `git clone` o `git pull` llegan ejecutables.

> **Una sola fuente de verdad.** Edita siempre en tu PC, haz commit y push, y en
> la instancia solo `git pull`. Si editas directamente en la EC2, las dos copias
> se separan y el primer `git pull` te va a pedir resolver conflictos o te va a
> borrar los cambios. Si ya tocaste archivos allá, sácalos antes de seguir:
> `git diff > ~/cambios-ec2.patch`.

## 5. El bundle de CAs de RDS

```bash
sudo curl -o /etc/ssl/certs/rds-global-bundle.pem \
  https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
ls -l /etc/ssl/certs/rds-global-bundle.pem
```

Sin este archivo, `sslmode=verify-full` falla: no hay contra qué validar el
certificado de RDS.

## 6. El `.env`

```bash
nano .env
```

Pega esto, reemplazando lo que va entre `<>`:

```ini
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<pega el valor generado abajo>
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DJANGO_HOSTS_EXTRA=
DJANGO_CSRF_TRUSTED_ORIGINS=
DJANGO_HTTPS=False

DB_NAME=herramientas
DB_HOST=<endpoint-de-rds>.us-east-1.rds.amazonaws.com
DB_PORT=5432
DB_SECRET_ARN=<arn-del-secreto>
AWS_REGION=us-east-1
DB_SSLMODE=verify-full
DB_SSLROOTCERT=/etc/ssl/certs/rds-global-bundle.pem
DB_CONN_MAX_AGE=60

AWS_STORAGE_BUCKET_NAME=<tu-bucket>
AWS_S3_URL_EXPIRE=3600
```

La clave secreta:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Y los permisos, que importan:

```bash
chmod 600 .env
ls -l .env        # debe decir -rw------- ubuntu ubuntu
```

Fíjate en lo que **no** está: `DB_USER` ni `DB_PASSWORD`. Salen del secreto.
`DJANGO_ALLOWED_HOSTS` lo sobrescribe `actualizar_hosts.sh` en cada arranque, así
que da igual qué pongas ahí.

`DJANGO_HOSTS_EXTRA` queda vacío por ahora; en la Fase 3d irá el dominio de API
Gateway, que sí es estable.

## 7. Verificar la conexión antes de migrar

```bash
python manage.py verificar_secreto
python manage.py verificar_db
```

`verificar_secreto` debe llegar hasta "El secreto trae username y password".
`verificar_db` debe mostrar `origen credenciales: AWS Secrets Manager (...)`,
la IP del servidor (distinta de la de la EC2) y `conexión cifrada: True`.

**Guarda esa salida: es la evidencia de la Actividad 5.** Si algo falla, los dos
comandos dicen en qué paso y qué permiso falta. No sigas hasta que ambos pasen.

## 8. Inicializar la base

```bash
python manage.py migrate
python manage.py crear_grupos
python manage.py createsuperuser
```

`crear_demo` no corre aquí: se niega con `DEBUG=False`, a propósito. Los usuarios
se crean en `/admin/` y se les asigna un grupo (Administrador / Bodega /
Consulta); para que alguien entre al admin, márcalo como staff.

## 9. Subir los estáticos a S3

```bash
python manage.py collectstatic --noinput
python manage.py s3_demo
```

Unos 130 archivos, alrededor de un minuto. `s3_demo` es la evidencia de la
Actividad 6. Si responde `AccessDenied`, es el perfil de instancia: vuelve al
paso 2.

## 10. gunicorn y nginx

```bash
sudo cp deploy/gunicorn.service /etc/systemd/system/herramientas.service
sudo systemctl daemon-reload && sudo systemctl enable --now herramientas
sudo systemctl status herramientas --no-pager

sudo cp deploy/nginx.conf /etc/nginx/sites-available/herramientas
sudo ln -sf /etc/nginx/sites-available/herramientas /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl restart nginx
```

La unidad ejecuta `actualizar_hosts.sh` antes de gunicorn, así que
`DJANGO_ALLOWED_HOSTS` se pone al día solo en cada arranque.

## 11. Probar de adentro hacia afuera

Este orden importa: cada paso descarta una capa.

```bash
curl -s http://127.0.0.1:8000/salud/        # gunicorn directo
curl -s http://127.0.0.1/salud/             # a través de nginx
```

Las dos deben devolver `{"estado": "ok", "base_de_datos": "ok"}`. Si la primera
funciona y la segunda no, el problema es nginx. Si ninguna, es gunicorn:

```bash
journalctl -u herramientas -n 50 --no-pager
```

Después, desde tu navegador: `http://IP-PUBLICA/salud/` y luego
`http://IP-PUBLICA/login/`.

**Y la prueba que cierra la Actividad 1:** entra a `/activos/`, abre el panel
"Registro de llamadas a la API" y edita una tarifa. Vas a ver
`POST /api/token/session/ → 200`, `GET /api/activos/ → 200`,
`PATCH /api/activos/N/ → 200`. Eso demuestra la cadena completa: frontend →
API con JWT → RDS. Confírmalo en la base:

```bash
python manage.py shell -c "from inventario.models import Activo; print(Activo.objects.values_list('codigo','tarifa_diaria'))"
```

## 12. Después de cada apagado del laboratorio

La IP pública cambia, el endpoint de RDS no.

```bash
ssh -i tu-clave.pem ubuntu@LA-IP-NUEVA
cd herramientas && source venv/bin/activate
sudo systemctl restart herramientas     # actualiza ALLOWED_HOSTS solo
python manage.py verificar_db           # confirma que RDS sigue respondiendo
```

Si RDS también quedó detenido, arráncalo desde la consola y espera unos minutos.

## 13. Errores típicos

| Síntoma | Causa |
|---|---|
| `ImproperlyConfigured: No se pudo leer DB_SECRET_ARN` | Falta el perfil de instancia (paso 2) o caducó la sesión del lab |
| `AccessDenied` en S3 | Lo mismo: perfil de instancia |
| `400 Bad Request` en todo | El host no está en `ALLOWED_HOSTS`: `sudo systemctl restart herramientas` |
| `502 Bad Gateway` | gunicorn caído: `journalctl -u herramientas -e` |
| Cuelga al conectar a la base | El Security Group `sg-herramientas-db` no apunta a `sg-herramientas-app` |
| `could not get server certificate` | Falta el bundle de CAs (paso 5) |
| `database "herramientas" does not exist` | Faltó *Initial database name* al crear RDS. Créala: `psql -h <endpoint> -U <master> -d postgres -c 'CREATE DATABASE herramientas'` |
| Proceso `Killed` | Falta memoria: swap (paso 3) o sube a `t3.small` |
| El CSS se ve roto tras una hora | Las URLs prefirmadas de S3 caducaron. Recarga (es esperado) |

## Lo que cambia en la Fase 3d (API Gateway)

Cuando pongamos API Gateway delante:

- `DJANGO_HOSTS_EXTRA` = el dominio de API Gateway (estable, no cambia)
- `DJANGO_CSRF_TRUSTED_ORIGINS` = `https://<dominio-de-api-gateway>`
- `DJANGO_HTTPS` **sigue en False**: API Gateway termina el TLS, y si activas
  `SECURE_SSL_REDIRECT` sin que nginx reciba `X-Forwarded-Proto: https`, Django
  entra en un bucle de redirecciones
