# Actividad 6: bucket S3 privado, cifrado y con acceso controlado

El bucket se crea **antes** de lanzar la EC2, porque el `collectstatic` del
despliegue ya va a subir los archivos directo a S3.

## 1. Crear el bucket

S3 → *Create bucket*. En **us-east-1**.

| Campo | Valor |
|---|---|
| Bucket name | `herramientas-estaticos-<algo-único>` |
| Object Ownership | **ACLs disabled (recommended)** — es el valor por defecto; no lo cambies |
| Block Public Access | **las 4 casillas marcadas** — por defecto así viene |
| Bucket Versioning | **Enable** |
| Default encryption | **SSE-S3 (SSE-S3)** con *Bucket Key* habilitada |

El nombre del bucket es **único a nivel mundial**, no solo en tu cuenta. Si te
dice que ya existe, agrégale algo tuyo al final.

Sobre el cifrado: desde 2023 S3 cifra con SSE-S3 por defecto, así que lo normal
es que ya venga activo. Igual entra a confirmarlo y **captura esa pantalla**:
es la evidencia de cifrado en reposo. Si prefieres SSE-KMS, funciona también,
pero el rol necesita además permisos `kms:Decrypt` y `kms:GenerateDataKey`; con
SSE-S3 no hay nada extra que configurar. La actividad acepta cualquiera de los dos.

Sobre las ACLs: tienen que quedar deshabilitadas, porque el código envía
`default_acl=None`. Si habilitas ACLs y Django intenta mandar una, S3 falla.

## 2. Política de bucket: rechazar tráfico sin TLS

Esto cubre el "permisos mediante IAM o políticas de bucket" con algo que además
es útil. Permisos → *Bucket policy* → *Edit*, reemplazando `TU-BUCKET`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "DenegarTraficoSinTLS",
      "Effect": "Deny",
      "Principal": "*",
      "Action": "s3:*",
      "Resource": [
        "arn:aws:s3:::TU-BUCKET",
        "arn:aws:s3:::TU-BUCKET/*"
      ],
      "Condition": {
        "Bool": { "aws:SecureTransport": "false" }
      }
    }
  ]
}
```

Solo deniega peticiones que no vayan por HTTPS, así que no te puede dejar fuera.
Si el laboratorio no te permite guardar políticas de bucket, sáltalo: el control
de acceso queda cubierto por IAM a través del `LabRole`.

**No agregues una política que dé acceso público.** La actividad dice
explícitamente que no hace falta hacer público el bucket, y nuestro mecanismo
controlado son las URLs prefirmadas.

## 3. Configurar el `.env` de la EC2

```ini
AWS_STORAGE_BUCKET_NAME=herramientas-estaticos-<lo-tuyo>
AWS_REGION=us-east-1
AWS_S3_URL_EXPIRE=3600
```

Igual que `DB_SECRET_ARN`: **vacío en tu equipo local**. Sin bucket definido,
el proyecto sigue usando disco local y WhiteNoise, y el desarrollo no cambia.

La EC2 necesita el perfil de instancia con el `LabRole` adjunto, el mismo que
lee el secreto de RDS. Sin él, boto3 no tiene credenciales y S3 responde
`AccessDenied`.

## 4. Subir los estáticos y comprobar

En la EC2:

```bash
python manage.py collectstatic --noinput
python manage.py s3_demo
```

`collectstatic` sube unos 130 archivos (sobre todo del admin de Django) y tarda
un minuto. `s3_demo` es tu evidencia: guarda un archivo **usando el
almacenamiento de Django**, no boto3 directo, para que quede demostrado el
camino real de la aplicación, y después verifica:

- `ServerSideEncryption` del objeto (`AES256` = SSE-S3, `aws:kms` = SSE-KMS)
- que la URL **sin firmar** responde **403**
- que la URL **prefirmada** responde **200**
- Block Public Access, cifrado por defecto y versionado del bucket

Captura la salida completa. Y pega la URL prefirmada en el navegador: se ve el
archivo. Espera a que caduque, recárgala, y verás el error de firma expirada.
Esas dos capturas juntas demuestran el acceso controlado mejor que cualquier
descripción.

Para dejar el archivo de prueba guardado y mostrarlo en la consola de S3:

```bash
python manage.py s3_demo --conservar
```

## 5. Cómo queda el acceso a los estáticos

Con `querystring_auth` activo, cada URL que genera `{% static %}` va firmada y
caduca en una hora. El bucket nunca se expone.

El efecto secundario: si alguien deja una página abierta más de una hora y el
navegador vuelve a pedir un CSS, recibe un 403 hasta recargar. Para un entorno
de evaluación no molesta. **La solución de producción es CloudFront con Origin
Access Control**: el bucket sigue privado, CloudFront es el único que puede
leerlo, y las URLs son estables y cacheables. Vale mencionarlo en el informe
como el siguiente paso, aunque la actividad no lo exige.

## 6. Las tres cosas que la actividad pide distinguir

| | Qué problema resuelve | Qué **no** resuelve |
|---|---|---|
| **Cifrado** (SSE-S3 / SSE-KMS) | Que los datos en los discos de AWS sean ilegibles sin la clave | No impide que alguien autorizado —o con permisos mal puestos— los descargue |
| **Control de acceso** (IAM, política de bucket, Block Public Access) | Quién puede pedir el objeto | No protege el contenido si el medio físico se filtra, ni evita que lo borres |
| **Versionado** | Recuperar una versión anterior tras sobrescribir o borrar | No oculta ni cifra nada; de hecho conserva **más** copias que proteger |

Son capas independientes. Un bucket cifrado y público sigue siendo un problema
de confidencialidad; uno privado y sin versionado sigue siendo un problema de
disponibilidad.
