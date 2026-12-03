# Actividad 8: respaldos y recuperación

## 1. Respaldos automáticos de RDS

RDS → `herramientas-db` → *Modify* → sección **Backup**:

| Campo | Valor |
|---|---|
| Backup retention period | **7 días** |
| Backup window | una ventana fuera de tu horario de pruebas |
| Copy tags to snapshots | activado |

*Continue* → **Apply immediately**.

Con retención en **0 los respaldos automáticos quedan desactivados**, y eso
también desactiva la recuperación a un punto en el tiempo. Cualquier valor de 1
a 35 los activa.

Cómo funcionan por dentro: RDS toma un respaldo completo diario dentro de tu
ventana y, además, **sube los logs de transacciones a S3 cada 5 minutos**. Esa
combinación es la que permite restaurar a cualquier momento del período de
retención, con granularidad de unos 5 minutos. No es solo "una copia al día".

Captura la pantalla de Backup con la retención configurada.

## 2. Snapshot manual

Desde la consola: RDS → `herramientas-db` → *Actions* → **Take snapshot** →
nombre `herramientas-db-manual-<fecha>`.

O desde la EC2, que es lo que vamos a automatizar:

```bash
bash deploy/respaldo_rds.sh herramientas-db 4
```

El script crea el snapshot con la fecha en el nombre y después **borra los
manuales antiguos dejando solo los 4 más recientes**, para no acumular costo.
Si la instancia está detenida —caso habitual cuando caduca la sesión del
laboratorio— avisa y no falla, para no romper la ejecución programada.

El cifrado se hereda: si la instancia está cifrada, el snapshot también. Esa es
la otra razón por la que el cifrado se decide al crear la base.

## 3. Snapshot manual y respaldo automático: la diferencia

| | Respaldo automático | Snapshot manual |
|---|---|---|
| Quién lo crea | RDS, en la ventana configurada | Tú, cuando quieras |
| Cuánto vive | El período de retención (1-35 días); se van borrando solos | **Hasta que tú lo borres**. Sin límite de tiempo |
| Al borrar la instancia | **Se eliminan** (salvo que pidas retenerlos) | **Sobreviven** |
| Recuperación puntual (PITR) | **Sí**, a cualquier momento de la retención | No. Solo al instante exacto del snapshot |
| Costo | Gratis hasta el tamaño de la base | Se cobra el almacenamiento |
| Para qué sirve | Recuperarse de un accidente reciente | Hitos que quieres conservar: antes de una migración, una entrega, un cierre contable |

**La diferencia que más importa en la práctica:** los automáticos se borran
junto con la instancia. Si alguien elimina la base por error, los respaldos
automáticos se van con ella. Un snapshot manual es lo único que queda. Por eso
antes de cualquier operación riesgosa se saca un snapshot manual, aunque haya
respaldos automáticos activos.

## 4. Alternativas de recuperación

| Opción | Cuándo se usa | Qué hay que saber |
|---|---|---|
| **Point-in-time recovery** | Un `DELETE` sin `WHERE` a las 14:32; quieres las 14:31 | Granularidad de ~5 min. Solo dentro de la retención |
| **Restaurar desde snapshot** | Volver a un hito conocido | Vuelve al instante del snapshot; se pierde lo posterior |
| **Exportar a S3** | Análisis, auditoría, archivo a largo plazo | Exporta en Parquet. No sirve para restaurar la base |
| **`pg_dump` / `pg_restore`** | Mover una tabla, o migrar a otro motor | Es lógico, no físico. Granularidad por tabla, lo que RDS no da |

**Y aquí está el detalle que sorprende a todo el mundo:** restaurar en RDS
**siempre crea una instancia nueva**. No existe "restaurar encima". La
consecuencia práctica es que la instancia restaurada tiene **un endpoint
distinto**, así que después de restaurar hay que:

1. Actualizar `DB_HOST` en el `.env` de la EC2
2. `sudo systemctl restart herramientas`
3. `python manage.py verificar_db` para confirmar

O renombrar las instancias para que la nueva tome el nombre de la vieja, que es
lo que se hace en producción para no tocar la configuración de las aplicaciones.

## 5. Un respaldo cada siete horas

Aquí está el punto de la actividad, y tiene truco: **los respaldos automáticos
de RDS no pueden hacer esto.** Solo aceptan una ventana diaria. Siete horas no
es un múltiplo ni un submúltiplo de 24, así que no hay forma de expresarlo con
la función nativa. Hay que programarlo por fuera.

### Por qué cron tampoco sirve

La respuesta intuitiva sería `0 */7 * * *`. Está mal, y vale explicarlo:

```
00:00  →  07:00  →  14:00  →  21:00  →  00:00 del día siguiente
  7h       7h        7h        3h
```

Dispara a las 0, 7, 14 y 21, y de ahí salta solo **3 horas** hasta la medianoche,
porque 24 no es divisible por 7. El intervalo no es constante. Cron piensa en
horas del reloj, no en intervalos.

### Opción A: temporizador de systemd (es lo que implementamos)

```bash
sudo cp deploy/respaldo-rds.service /etc/systemd/system/
sudo cp deploy/respaldo-rds.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now respaldo-rds.timer

systemctl list-timers respaldo-rds.timer --no-pager   # cuándo corre la próxima
sudo systemctl start respaldo-rds.service             # probarlo ahora mismo
journalctl -u respaldo-rds.service -n 30 --no-pager   # ver el resultado
```

`OnUnitActiveSec=7h` cuenta siete horas **desde la ejecución anterior**, sin
importar la hora del reloj, así que el intervalo sí es constante.
`Persistent=true` recupera la ejecución perdida si la máquina estuvo apagada.

Funciona en el laboratorio porque usa el perfil de instancia que ya tiene la
EC2; no hace falta crear ningún rol IAM, que es justo lo que el lab restringe.

**Su defecto, y hay que decirlo:** depende de que la EC2 esté encendida. Si la
instancia está apagada, no hay respaldo. Para un respaldo de la base de datos,
eso es una dependencia que no debería existir.

### Opción B: EventBridge Scheduler (la respuesta de producción)

EventBridge Scheduler acepta `rate(7 hours)`, que es un intervalo real, y
apunta directo a la API de RDS (`rds:CreateDBSnapshot`) o a una Lambda. No
depende de ninguna máquina encendida: es el servicio de AWS el que dispara.

El problema en el laboratorio es que el scheduler necesita un rol IAM propio
que pueda asumir, y el Learner Lab restringe la creación de roles. Inténtalo
—si el `LabRole` resulta asumible por `scheduler.amazonaws.com`, funciona— y si
no, documéntalo como la arquitectura correcta y entrega la Opción A como
implementación. Esa comparación, con el motivo real de la elección, es mejor
respuesta que cualquiera de las dos por separado.

## 6. Evidencia a capturar

1. Pantalla de Backup de RDS con la retención en 7 días
2. Lista de snapshots mostrando el automático y el manual juntos
3. Salida de `bash deploy/respaldo_rds.sh`
4. `systemctl list-timers respaldo-rds.timer` con la próxima ejecución
5. La pantalla de *Restore to point in time* (sin ejecutarla), que muestra el
   rango de tiempo disponible: es la prueba visual de que PITR está activo
