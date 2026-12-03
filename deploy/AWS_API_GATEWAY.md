# Actividad 4: API Gateway delante del backend, con límite de solicitudes

## 1. HTTP API o REST API: qué usar y por qué

La actividad pide investigar las dos y justificar la elección. El resumen real:

| | HTTP API | REST API |
|---|---|---|
| Costo | ~70% más barato | Más caro |
| Latencia | Menor | Mayor |
| Throttling por etapa y por ruta | Sí | Sí |
| Claves de API y planes de uso (cuotas por cliente) | **No** | Sí |
| AWS WAF asociable | **No** | Sí |
| Caché de respuestas | No | Sí |
| Transformación de peticiones | Limitada | Mapping templates completos |
| Integración HTTP a un backend propio | Sí (HTTP_PROXY) | Sí |

**Elegimos HTTP API.** Lo que este proyecto necesita de API Gateway es ponerse
delante de una EC2 y aplicar un límite de solicitudes por etapa; eso HTTP API lo
hace completo, más barato y con menos latencia. Los planes de uso y la caché no
aportan nada aquí: no hay clientes externos a los que repartir claves, y la
autenticación ya la resuelve el JWT de la propia aplicación.

**La contrapartida honesta, y conviene decirla en el informe:** AWS WAF no se
puede asociar a una HTTP API. Si el requisito fuera filtrar por reglas de capa 7
—inyección SQL, listas de IP, reglas administradas— habría que usar REST API, o
poner CloudFront o un ALB delante. Confírmalo en la consola: al asociar un WAF,
la HTTP API simplemente no aparece en la lista de recursos disponibles. Como la
actividad no exige desplegar WAF, la decisión se sostiene.

## 2. Antes de nada: la IP que cambia

La integración HTTP_PROXY guarda una **URL fija** apuntando a tu EC2. Cuando el
laboratorio apaga la instancia, la IP pública cambia y API Gateway queda
apuntando al vacío: todo responde 503.

**Intenta primero una Elastic IP.** EC2 → *Elastic IPs* → *Allocate* →
*Associate* con `herramientas-app`. Si el laboratorio te lo permite, la IP deja
de cambiar y no vuelves a tocar la integración. Mientras esté asociada a una
instancia en marcha no se cobra; libérala al terminar el proyecto, porque una
Elastic IP sin asociar **sí cuesta**.

Si el lab la bloquea, usa el script de respaldo tras cada arranque:

```bash
# En la EC2, una vez:
curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o /tmp/awscli.zip
sudo apt install -y unzip && unzip -q /tmp/awscli.zip -d /tmp && sudo /tmp/aws/install

# Tras cada arranque:
bash deploy/actualizar_integracion.sh <api-id>
```

## 3. Crear la HTTP API

API Gateway → *Create API* → **HTTP API** → *Build*.

**Integración:** *Add integration* → **HTTP URI**
- Method: `ANY`
- URL: `http://<IP-o-ELASTIC-IP-de-la-EC2>/{proxy}`

**Nombre:** `herramientas-api`

**Rutas:** una sola basta.
- Method `ANY`, Resource path `/{proxy+}` → la integración de arriba

**Etapa:** deja `$default` con *Auto-deploy* activado. Así la URL no lleva
prefijo de etapa y queda limpia:
`https://<api-id>.execute-api.us-east-1.amazonaws.com/`

El `{proxy}` de la URL de integración y el `{proxy+}` de la ruta se
corresponden: API Gateway toma lo que venga después del dominio y lo reenvía
tal cual al backend. `/salud/` llega a la EC2 como `/salud/`.

## 4. Configurar el límite de solicitudes

API Gateway → tu API → **Stages** → `$default` → *Default route throttling* →
*Edit*:

| Campo | Valor |
|---|---|
| Throttling rate (requests per second) | **2** |
| Throttling burst | **5** |

Guarda. Con auto-deploy aplica de inmediato.

Cómo funciona: es una **cubeta de fichas**. La ráfaga (5) es el tamaño de la
cubeta, o sea cuántas peticiones simultáneas se aceptan de golpe. La tasa (2) es
la velocidad a la que se rellena, o sea el ritmo sostenido. Si llegan 30
peticiones a la vez, pasan unas 5 y el resto recibe `429 Too Many Requests`.

Captura esta pantalla: es la evidencia de configuración.

## 5. Ajustar Django

En el `.env` de la EC2:

```ini
DJANGO_HOSTS_EXTRA=<api-id>.execute-api.us-east-1.amazonaws.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://<api-id>.execute-api.us-east-1.amazonaws.com
DJANGO_HTTPS=False
```

```bash
sudo systemctl restart herramientas
```

**`DJANGO_HTTPS` se queda en `False`, y esto importa.** API Gateway termina el
TLS y habla HTTP con tu EC2. Si activas `DJANGO_HTTPS=True`, Django enciende
`SECURE_SSL_REDIRECT` y, como nginx recibe una petición HTTP, responde con una
redirección a HTTPS que vuelve a entrar por el mismo camino: bucle infinito de
redirecciones. El tráfico igual va cifrado entre el cliente y API Gateway.

`DJANGO_HOSTS_EXTRA` lo conserva `actualizar_hosts.sh` en cada reinicio, así que
el dominio de API Gateway no se pierde cuando cambia la IP.

## 6. Probar y generar la evidencia

```bash
# Que la cadena completa responde
curl -s https://<api-id>.execute-api.us-east-1.amazonaws.com/salud/
```

Debe devolver `{"estado": "ok", "base_de_datos": "ok"}`. Eso ya demuestra la
integración: cliente → API Gateway → EC2 → RDS.

El endpoint de la API con JWT, pasando por API Gateway:

```bash
BASE=https://<api-id>.execute-api.us-east-1.amazonaws.com
TOKEN=$(curl -s -X POST $BASE/api/token/ \
  -H "Content-Type: application/json" \
  -d '{"username":"tu-usuario","password":"tu-clave"}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['access'])")

curl -s $BASE/api/activos/ -H "Authorization: Bearer $TOKEN"
```

Si eso devuelve la lista de activos, tienes el endpoint expuesto por API Gateway
**con autenticación JWT atravesando el gateway**: API Gateway reenvía el header
`Authorization` sin tocarlo.

Y la prueba del límite:

```bash
bash deploy/probar_throttling.sh $BASE/salud/ 30
```

Salida esperada, más o menos:

```
Respuestas:
     24 x HTTP 429
      6 x HTTP 200

  aceptadas (200) : 6
  limitadas (429) : 24
```

**No esperes exactamente 5 aceptadas.** Los límites de API Gateway son objetivos
de throttling, no un corte exacto en cada umbral; la propia pauta lo advierte.
Lo que hay que demostrar es que al superar el límite aparecen los 429.

Captura la salida del script. Si quieres verlo de a una petición:

```bash
curl -i $BASE/salud/    # repítelo rápido varias veces
```

El rechazo trae `HTTP/2 429` y el cuerpo `{"message":"Too Many Requests"}`.

## 7. Los cuatro conceptos que la actividad pide distinguir

| | Pregunta que responde | Dónde está en este proyecto |
|---|---|---|
| **Autenticación** | ¿Quién eres? | JWT de la aplicación (`/api/token/`); Django valida la firma |
| **Autorización** | ¿Puedes hacer *esto*? | Permisos por grupo en DRF: `Consulta` lee, `Bodega` escribe, 403 si no corresponde |
| **Rate limiting** | ¿Cuántas veces, en qué lapso? | Throttling de la etapa: 2 rps, ráfaga 5 |
| **Protección DDoS** | ¿Es tráfico legítimo o un ataque de volumen? | AWS Shield Standard, activo sin configurar |

La diferencia de fondo entre las dos últimas, que es donde suele confundirse:
el **rate limiting** trata a todos igual y protege tu backend de la
sobrecarga, incluso si el exceso es un cliente propio mal programado. La
**protección DDoS** identifica y absorbe tráfico malicioso de volumen antes de
que llegue a tu aplicación, en la red de AWS. Un límite de 2 rps no te salva de
un DDoS: los 429 los seguiría generando tu gateway, consumiendo capacidad.

## 8. Shield y WAF (solo conocimiento)

**AWS Shield Standard** está activo en todas las cuentas sin costo ni
configuración, y mitiga ataques de capa 3 y 4 (inundaciones SYN, UDP,
amplificación por reflexión). **Shield Advanced** es de pago, añade mitigación
de capa 7, respuesta de un equipo de AWS y protección del gasto si un ataque te
infla la factura.

**AWS WAF** es otra cosa: un firewall de aplicación que inspecciona el contenido
de cada petición y aplica reglas —inyección SQL, cross-site scripting, listas de
IP, límites por IP, grupos de reglas administrados por AWS. Donde WAF habría
servido en este proyecto es en el XSS que encontró SonarQube: una regla
administrada lo habría bloqueado en el borde, aunque la corrección correcta
siga siendo la del código.

Como se dijo en la sección 1, WAF no se asocia a una HTTP API. Para usarlo aquí
habría que cambiar a REST API o poner CloudFront delante.

## 9. Limitación conocida: las páginas HTML

Con integración HTTP_PROXY, API Gateway habla con tu EC2 usando el `Host` del
backend, no el del gateway. Para los endpoints JSON (`/salud/`, `/api/...`) eso
es indiferente. Pero las páginas HTML que dependen de redirecciones —el login,
por ejemplo— pueden devolver una redirección hacia la IP de la EC2 y sacarte del
gateway.

Por eso la evidencia de esta actividad se toma sobre `/salud/` y `/api/activos/`,
que es exactamente lo que la actividad pide: "exposición de al menos un endpoint
mediante API Gateway". El frontend HTML sigue entrando directo a la EC2.

La solución de producción es un dominio propio en API Gateway, o un ALB en lugar
de la integración HTTP directa, para que el `Host` que ve la aplicación sea el
público. Vale mencionarlo como siguiente paso.
