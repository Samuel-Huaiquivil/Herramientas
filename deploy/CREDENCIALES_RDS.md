# Credenciales de RDS gestionadas por Secrets Manager

Tu instancia quedó con *Manage master credentials in AWS Secrets Manager*. Eso
es lo correcto para la actividad, pero tiene una consecuencia: **el secreto rota
cada 7 días por defecto**. Si pegas la contraseña en el `.env`, el despliegue
deja de funcionar en la primera rotación.

La solución no es sacar la contraseña del secreto, sino que Django **lea el
secreto** en vez de guardar una copia. El código ya está listo: si defines
`DB_SECRET_ARN`, `settings.py` obtiene usuario y contraseña desde Secrets
Manager con boto3, usando el perfil de instancia de la EC2 (el `LabRole`). No
hacen falta claves de acceso ni queda la contraseña en ningún archivo.

## Lo que tienes que hacer ahora

### 1. Anotar el ARN del secreto

RDS → `herramientas-db` → pestaña **Configuration** → sección *Master
Credentials* → enlace *Manage in Secrets Manager*. Copia el **Secret ARN**
completo (`arn:aws:secretsmanager:us-east-1:...:secret:rds!db-xxxx-xxxx`).

### 2. Decidir qué hacer con la rotación

**Opción A — apagar la rotación mientras dure el proyecto (recomendada)**

Secrets Manager → el secreto → pestaña **Rotation** → *Edit rotation* → apagar.
El secreto se mantiene, la gestión segura se mantiene, y nada se rompe a mitad
de una demostración. En el informe lo justificas: la rotación está disponible y
se desactivó durante la evaluación para tener un entorno estable; en producción
se deja activa con una estrategia de recarga.

**Opción B — dejar la rotación activa**

Entonces, cada vez que rote, hay que reiniciar la aplicación para que vuelva a
leer el secreto:

```bash
sudo systemctl restart gunicorn
```

Es la opción honesta pero te deja una bomba de tiempo: si rota el día de la
entrega y no te acuerdas, la aplicación aparece caída sin razón aparente.

**Opción C — usuario de aplicación aparte (lo que harías en producción)**

El usuario master, rotando en Secrets Manager, se usa **solo** para migraciones.
Django se conecta con un rol propio que únicamente puede leer y escribir datos,
sin permisos para crear o borrar tablas. Conectado como master:

```sql
CREATE ROLE django_app LOGIN PASSWORD 'una-clave-larga-y-aleatoria';
GRANT CONNECT ON DATABASE herramientas TO django_app;
\c herramientas
GRANT USAGE ON SCHEMA public TO django_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO django_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO django_app;
-- Para las tablas que creen las próximas migraciones:
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO django_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO django_app;
```

Con esto, las migraciones se ejecutan pasando el ARN del master por delante
(python-dotenv no sobrescribe variables que ya existen, así que la de la línea
de comandos gana):

```bash
DB_SECRET_ARN='arn:...:secret:rds!db-xxxx' python manage.py migrate
```

y el día a día corre como `django_app`. Ventaja real: si alguien compromete la
aplicación, no puede borrar tablas. Desventaja: dos credenciales que mantener.

**Mi recomendación:** la A para avanzar, y describes la C en el informe como la
arquitectura de producción. Si quieres implementar la C, dime y la dejo lista.

### 3. Configurar el `.env` de la EC2 (Fase 3c)

> **Esto no funciona en tu equipo local, y no es un error.** `DB_SECRET_ARN`
> necesita tres cosas que tu PC no tiene: credenciales de AWS (vienen del perfil
> de instancia de la EC2), acceso de red a RDS (el Security Group lo bloquea a
> propósito) y que la contraseña del secreto sirva para la base a la que te
> conectas (en local es tu PostgreSQL, que tiene otra). En tu `.env` local deja
> `DB_SECRET_ARN` vacío y usa `DB_USER` y `DB_PASSWORD`.

```ini
DB_NAME=herramientas
DB_HOST=herramientas-db.xxxx.us-east-1.rds.amazonaws.com
DB_PORT=5432
DB_SECRET_ARN=arn:aws:secretsmanager:us-east-1:...:secret:rds!db-xxxx-xxxx
AWS_REGION=us-east-1
DB_SSLMODE=verify-full
DB_SSLROOTCERT=/etc/ssl/certs/rds-global-bundle.pem
# DB_USER y DB_PASSWORD no se definen: salen del secreto
```

La EC2 necesita el perfil de instancia con el `LabRole` adjunto, o boto3 no
tendrá credenciales. Eso se configura al lanzar la instancia en la Fase 3c, y
es el mismo rol que vamos a usar para S3.

### 4. Verificar

```bash
python manage.py verificar_secreto   # diagnostica la lectura del secreto
python manage.py verificar_db        # muestra el origen de las credenciales
```

En la sección 1 debe decir:

```
origen credenciales   : AWS Secrets Manager (arn:aws:secretsmanager:...)
```

Esa línea, junto a la captura del secreto en la consola, es tu evidencia de
"gestión segura de credenciales": la contraseña no está en el código, no está
en el `.env`, no está en git, y cada lectura queda registrada en CloudTrail.

## Para el informe: por qué esto es mejor que una contraseña en el `.env`

| | Contraseña en `.env` | Secrets Manager |
|---|---|---|
| Dónde vive | Archivo en el disco de la EC2 | Servicio gestionado, cifrado con KMS |
| Quién la ve | Cualquiera con acceso al servidor o a un respaldo | Solo quien tenga el permiso IAM |
| Rotación | Manual, y en la práctica nunca | Automática cada 7 días |
| Auditoría | Ninguna | Cada acceso queda en CloudTrail |
| Al clonar el repo | Riesgo de subirla por error | No hay nada que subir |
