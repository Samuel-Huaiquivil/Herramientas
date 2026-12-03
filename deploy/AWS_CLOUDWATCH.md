# Actividad 7: monitoreo con CloudWatch

## 1. Ver las métricas de la EC2

CloudWatch → **Metrics** → *All metrics* → **EC2** → *Per-Instance Metrics* →
filtra por el ID de tu instancia.

Lo que EC2 publica **sin instalar nada**:

| Métrica | Qué mide |
|---|---|
| `CPUUtilization` | Porcentaje de uso de CPU. La métrica central de la actividad |
| `NetworkIn` / `NetworkOut` | Bytes de entrada y salida |
| `NetworkPacketsIn` / `Out` | Paquetes |
| `DiskReadOps` / `DiskWriteOps` | Operaciones en los discos de instancia |
| `DiskReadBytes` / `DiskWriteBytes` | Bytes leídos y escritos |
| `StatusCheckFailed` | Falla de chequeo del sistema o de la instancia |
| `CPUCreditBalance` | Créditos de CPU restantes (instancias T) |

**Lo que NO aparece, y vale decirlo en el informe:** memoria usada y espacio
libre en disco. CloudWatch ve la instancia desde fuera, desde el hipervisor, y
desde ahí no se puede saber cuánta RAM está usando el sistema operativo. Para
esas métricas hay que instalar el **CloudWatch Agent** dentro de la máquina.
Es una distinción conceptual importante: la plataforma mide lo que puede
observar desde fuera; todo lo de dentro requiere un agente.

Para RDS: *All metrics* → **RDS** → tienes `CPUUtilization`,
`DatabaseConnections`, `FreeStorageSpace`, `ReadLatency`, `WriteLatency`,
`FreeableMemory`.

## 2. Ojo con el período: la trampa de los 5 minutos

Por defecto la EC2 usa **monitoreo básico**, que publica cada **5 minutos**. Si
creas una alarma con período de 1 minuto, va a quedar permanentemente en
`INSUFFICIENT_DATA`: no hay un dato por minuto que evaluar.

Dos salidas: usar período de **5 minutos** (gratis, lo recomendado aquí), o
activar *Detailed monitoring* en la instancia para tener datos por minuto, que
tiene costo.

## 3. Crear el tema SNS para las notificaciones

SNS → **Topics** → *Create topic* → **Standard**
- Name: `alertas-herramientas`

Luego *Create subscription*:
- Protocol: **Email**
- Endpoint: tu correo

**Y ahora el paso que todos olvidan:** abre tu correo y haz clic en
*Confirm subscription*. Mientras la suscripción esté en `Pending confirmation`,
la alarma se va a disparar y **la notificación no va a llegar a ninguna parte**,
sin ningún error visible. Confírmalo y verifica que el estado diga `Confirmed`.

## 4. Crear la alarma

CloudWatch → **Alarms** → *Create alarm* → *Select metric* → EC2 →
*Per-Instance Metrics* → tu instancia → `CPUUtilization`.

| Campo | Valor |
|---|---|
| Statistic | Average |
| Period | **5 minutes** |
| Threshold type | Static |
| Condition | Greater than **70** |
| Datapoints to alarm | 2 de 2 |
| Missing data treatment | Treat as missing |
| Notification (In alarm) | el tema `alertas-herramientas` |
| Alarm name | `herramientas-cpu-alta` |

`2 de 2` evita el falso positivo: un pico de CPU de cinco minutos no es un
problema; diez minutos sostenidos sobre 70% sí. Eso es la diferencia entre una
alarma útil y una que nadie mira porque suena todo el tiempo.

Captura la configuración y el estado de la alarma. Con eso la actividad está
cubierta: la pauta dice explícitamente que no hace falta provocar una falla real.

## 5. Si quieres verla dispararse de verdad

Hay dos formas, y la primera es mucho mejor:

**Forzar el estado (recomendado):** prueba la cadena completa hasta el correo
sin consumir CPU ni esperar diez minutos.

```bash
aws cloudwatch set-alarm-state \
  --alarm-name herramientas-cpu-alta \
  --state-value ALARM \
  --state-reason "Prueba de la notificación"
```

Te llega el correo de SNS en segundos. Captura el correo: es la evidencia de que
la notificación funciona de punta a punta. La alarma vuelve sola a su estado
real en la siguiente evaluación.

**Generar carga real:** más lento y menos limpio, pero más "auténtico".

```bash
sudo apt install -y stress-ng
stress-ng --cpu 2 --timeout 700s
```

Necesita unos 12 minutos para cumplir los dos períodos de 5 minutos.

## 6. Un panel para la evidencia

CloudWatch → **Dashboards** → *Create dashboard* → `herramientas`.

Agrega cuatro widgets de línea: `CPUUtilization` de la EC2, `NetworkIn`/`Out`
de la EC2, `DatabaseConnections` de RDS y `FreeStorageSpace` de RDS. Una sola
captura de este panel sirve como evidencia de "dashboard o métricas de
CloudWatch".

## 7. Métricas, logs y alarmas: la distinción que pide la actividad

| | Qué es | Ejemplo en este proyecto | Para qué sirve |
|---|---|---|---|
| **Métrica** | Serie temporal de números, agregada en intervalos | `CPUUtilization` cada 5 min | Ver tendencias, comparar períodos, medir capacidad |
| **Log** | Registro de eventos individuales, con texto | La petición `PATCH /api/activos/3/ 200` en el log de gunicorn | Investigar **qué pasó** en un caso concreto |
| **Alarma** | Regla que vigila una métrica y cambia de estado | "CPU > 70% dos períodos seguidos" | Avisar sin que nadie esté mirando |

La relación entre los tres: la **métrica** te dice que algo está mal
("la CPU está al 95%"), el **log** te dice por qué ("estas 40.000 peticiones
vienen de la misma IP"), y la **alarma** es lo que hace que te enteres a las
tres de la mañana. Ninguno reemplaza a los otros: una métrica sin alarma solo
sirve si alguien mira el panel, y una alarma sin logs te avisa del problema pero
no te deja diagnosticarlo.

## 8. Opcional: enviar los logs de la aplicación a CloudWatch

No lo exige la actividad, pero es lo que convierte la tabla de arriba en algo
demostrable, porque te da los tres elementos en la misma consola.

```bash
sudo apt install -y amazon-cloudwatch-agent || \
  { curl -fsSLO https://amazoncloudwatch-agent.s3.amazonaws.com/ubuntu/amd64/latest/amazon-cloudwatch-agent.deb && \
    sudo dpkg -i amazon-cloudwatch-agent.deb; }
sudo /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-config-wizard
```

En el asistente: pide las métricas del sistema (ahí aparecen memoria y disco) y
añade como log la salida de gunicorn. Como la unidad escribe en journald, la
ruta más simple es volcarla a un archivo:

```bash
sudo journalctl -u herramientas -f --no-pager >> /var/log/herramientas.log &
```

El agente usa el perfil de instancia, así que no hay credenciales que configurar.
