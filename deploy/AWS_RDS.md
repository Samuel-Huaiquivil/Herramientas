# Actividad 5: PostgreSQL en Amazon RDS, separado y cifrado

**Orden obligatorio.** El cifrado en reposo solo se puede activar **al crear** la
instancia. Si creas RDS sin cifrado, activarlo después obliga a sacar un
snapshot, cifrarlo y restaurarlo en una instancia nueva. Hazlo bien la primera vez.

## 0. Antes de tocar nada

- Región: **US East (N. Virginia) / us-east-1**. El Learner Lab solo permite esa
  y us-west-2; en cualquier otra la consola da errores de acceso.
- **Prueba primero si el laboratorio te deja cifrar.** Entra a KMS →
  *AWS managed keys* y busca `aws/rds`. Si la ves, el cifrado va a funcionar.
  Si KMS te da *access denied*, avísame antes de seguir: cambiamos el enfoque
  de la actividad.

### El problema de las 4 horas

La sesión del laboratorio se cierra a las 4 horas y apaga lo que esté corriendo.
Consecuencias concretas:

- **El endpoint de RDS no cambia** cuando la instancia se detiene y vuelve a
  arrancar. Ese nombre `...rds.amazonaws.com` lo puedes dejar fijo en el `.env`.
- **La IP pública de la EC2 sí cambia** en cada apagado. Eso lo resolvemos en
  la Fase 3c.
- Una instancia RDS detenida arranca sola a los 7 días. No es un problema, pero
  explica cargos que aparecen "sin que hicieras nada".

Planifica cada sesión para terminar un bloque y **captura la evidencia en el
momento**, no al final.

## 1. Crear los dos Security Groups

Esto va primero porque el SG de la base necesita referenciar al de la aplicación.
EC2 → Network & Security → **Security Groups** → *Create security group*.

**SG de la aplicación** — `sg-herramientas-app`
| Tipo | Puerto | Origen |
|---|---|---|
| SSH | 22 | **Mi IP** (nunca `0.0.0.0/0`) |
| HTTP | 80 | `0.0.0.0/0` |
| HTTPS | 443 | `0.0.0.0/0` |

**SG de la base de datos** — `sg-herramientas-db`
| Tipo | Puerto | Origen |
|---|---|---|
| PostgreSQL | 5432 | **`sg-herramientas-app`** (el grupo, no una IP) |

Esa única regla es el corazón de la actividad: el 5432 no está abierto a
internet ni a un rango de IPs, sino **solo a lo que viva en el SG de la
aplicación**. Si mañana cambia la IP de la EC2, la regla sigue valiendo.
Captura esta pantalla: es la evidencia de "Security Groups que restrinjan el
acceso al puerto 5432".

## 2. Crear la instancia RDS

RDS → *Create database*. Valores que importan:

| Campo | Valor | Por qué |
|---|---|---|
| Método | Standard create | El fácil no deja elegir cifrado |
| Motor | PostgreSQL 16 | Coincide con el desarrollo local |
| Templates | Free tier | Controla el gasto del crédito |
| Availability | **Single DB instance** | El laboratorio no permite standby |
| DB instance identifier | `herramientas-db` | |
| Master username | `herramientas_app` | No uses `postgres` |
| Credentials management | ver nota abajo | |
| Instance class | **db.t3.micro** | El lab solo acepta nano/micro/small/medium |
| Storage | 20 GB gp3, **sin autoescalado** | Evita cargos sorpresa |
| Public access | **No** | Solo se alcanza desde la VPC |
| VPC security group | **Choose existing → `sg-herramientas-db`** | Borra el `default` |
| **Encryption** | **☑ Enable encryption**, clave `aws/rds` | ⚠️ **Irreversible después** |
| Initial database name | `herramientas` | En *Additional configuration*. Si lo dejas vacío, RDS no crea ninguna base |
| Backups | ver Actividad 8 | Lo configuramos en la Fase 4 |

**Sobre las credenciales:** si la opción *Manage master credentials in AWS
Secrets Manager* aparece habilitada, úsala — es la respuesta correcta a
"gestión segura de credenciales". Si el laboratorio la bloquea (IAM está
restringido), usa *Self managed* con una contraseña larga y aleatoria, y la
gestionamos con el `.env` en modo 600 en la Fase 3c. Dime cuál de las dos te
dejó el lab.

**No olvides el nombre de la base inicial.** Es el error más común: la instancia
queda creada pero sin la base `herramientas`, y Django falla con
`database "herramientas" does not exist`.

Tarda entre 5 y 10 minutos en quedar *Available*.

## 3. Verificar el cifrado en reposo

RDS → `herramientas-db` → pestaña **Configuration** → sección *Storage*:

- `Encryption: Enabled`
- `KMS key: aws/rds` (con su ARN)

Captura esa pantalla. Es la evidencia de cifrado en reposo, y es la única forma
de verlo: por SQL no se puede consultar.

Anota también el **Endpoint** completo (`herramientas-db.xxxx.us-east-1.rds.amazonaws.com`).

## 4. Conectar Django

Esto se hace **desde la EC2** (Fase 3c), no desde tu Windows: la base no es
pública, así que desde tu máquina no responde — y eso es exactamente lo que
queremos demostrar.

En el `.env` de la EC2:

```ini
DB_NAME=herramientas
DB_USER=herramientas_app
DB_PASSWORD=la-que-definiste
DB_HOST=herramientas-db.xxxx.us-east-1.rds.amazonaws.com
DB_PORT=5432
DB_SSLMODE=verify-full
DB_SSLROOTCERT=/etc/ssl/certs/rds-global-bundle.pem
```

Descarga el bundle de CAs en la EC2:

```bash
sudo curl -o /etc/ssl/certs/rds-global-bundle.pem \
  https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
```

Y verifica:

```bash
python manage.py verificar_db
python manage.py migrate
python manage.py crear_grupos
python manage.py crear_demo
```

`verificar_db` te imprime el host, la IP del servidor y si la conexión va
cifrada, con el protocolo y el cifrado negociado. Esa salida es tu evidencia de
cifrado en tránsito y de que la base está separada de la EC2 (la IP del
servidor no es la de la máquina).

## 5. Comprobar que el aislamiento funciona

Vale tanto como la captura de la configuración: demostrar que **no** se puede
entrar por fuera.

```powershell
# Desde tu Windows: debe quedarse colgado y fallar por timeout
Test-NetConnection herramientas-db.xxxx.us-east-1.rds.amazonaws.com -Port 5432
```

```bash
# Desde la EC2: debe conectar
nc -zv herramientas-db.xxxx.us-east-1.rds.amazonaws.com 5432
```

El primero falla porque *Public access: No* y el SG solo admite al SG de la
aplicación. El segundo funciona. Captura los dos.

## 6. Diferencias que la actividad pide distinguir

| | Qué protege | Dónde se configura |
|---|---|---|
| Cifrado en reposo | Los datos escritos en disco y en los snapshots, si alguien obtiene el medio físico | Al **crear** RDS (KMS) |
| Cifrado en tránsito (TLS) | Los datos viajando entre la EC2 y RDS, contra sniffing y man-in-the-middle | `sslmode` en el cliente |
| Security Group | Quién puede **llegar** al puerto 5432 | SG de la base |
| Credenciales | Quién puede **autenticarse** una vez que llegó | Secrets Manager o `.env` |

Son cuatro capas independientes: el cifrado en reposo no protege el tráfico, y
TLS no protege el disco. Un SG bien puesto no reemplaza a ninguno de los dos.
