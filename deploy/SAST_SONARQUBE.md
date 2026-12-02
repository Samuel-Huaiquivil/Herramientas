# Actividad 2 (parte SAST): análisis estático con SonarQube

Pasos en orden. No avances hasta que el anterior funcione.

## 1. Levantar SonarQube

```powershell
cd deploy\sonarqube
docker compose up -d
docker compose ps          # los dos contenedores deben quedar "running"
docker compose logs -f sonarqube
```

Espera a ver `SonarQube is operational` en los logs (tarda 1-3 minutos la
primera vez). Luego abre <http://localhost:9000>.

**Si el contenedor `sonarqube` se reinicia o muere solo**, casi siempre es
Elasticsearch pidiendo más memoria virtual. En Windows con WSL2:

```powershell
wsl -d docker-desktop sysctl -w vm.max_map_count=524288
```

y vuelve a levantar. Para que sobreviva al reinicio, crea `C:\Users\MSI\.wslconfig`:

```ini
[wsl2]
kernelCommandLine = sysctl.vm.max_map_count=524288
```

## 2. Crear el proyecto y el token

1. Entra con `admin` / `admin`. Te va a exigir cambiar la contraseña.
2. **Create a local project**.
   - Project display name: `Control de Herramientas`
   - **Project key: `herramientas-django`** ← tiene que coincidir exactamente
     con `sonar.projectKey` de `sonar-project.properties`
   - Branch principal: `main`
3. *Analyze locally* → genera un token y **cópialo** (se muestra una sola vez).
   Empieza con `sqp_`.

Guárdalo como variable de entorno de la sesión, no en un archivo:

```powershell
$env:SONAR_TOKEN = "sqp_pega_aqui_tu_token"
```

## 3. Generar la cobertura de pruebas

SonarQube no ejecuta las pruebas: lee el reporte que tú generas.

```powershell
cd C:\Users\MSI\Desktop\Herramientas
venv\Scripts\activate
coverage run --source=config,inventario manage.py test inventario inventario.tests_api
coverage xml
```

Esto crea `coverage.xml` en la raíz, que es lo que apunta
`sonar.python.coverage.reportPaths`.

## 4. Ejecutar el escaneo

Desde la raíz del proyecto, en PowerShell:

```powershell
docker run --rm `
  -e SONAR_HOST_URL="http://host.docker.internal:9000" `
  -e SONAR_TOKEN="$env:SONAR_TOKEN" `
  -v "${PWD}:/usr/src" `
  sonarsource/sonar-scanner-cli
```

`host.docker.internal` es cómo un contenedor alcanza el puerto 9000 del host.
Si te da error de conexión, la alternativa es poner el escáner en la misma red
de Docker y usar el nombre del servicio:

```powershell
docker run --rm --network sonarqube_default `
  -e SONAR_HOST_URL="http://sonarqube:9000" `
  -e SONAR_TOKEN="$env:SONAR_TOKEN" `
  -v "${PWD}:/usr/src" `
  sonarsource/sonar-scanner-cli
```

Al terminar debe decir `EXECUTION SUCCESS`. Refresca
<http://localhost:9000/dashboard?id=herramientas-django>.

## 5. Hallazgos que vas a encontrar

Los cuatro son reales y están en el código. Para la actividad basta documentar
**uno**, pero conviene revisarlos todos: de cada uno hay que decidir si se
corrige o se justifica.

| Dónde | Qué detecta | Tratamiento |
|---|---|---|
| `inventario/templates/inventario/activo_list.html` | XSS almacenado: datos de la API insertados con `innerHTML` | **Ya corregido** con `createElement` + `textContent`. Para capturarlo hay que reproducirlo (ver abajo) |
| `inventario/management/commands/crear_demo.py:14` | Contraseña por defecto en el código (`cambiar123`) | A decidir: justificar (comando solo para datos de prueba local) o exigir el argumento |
| `config/settings.py:26` | Clave secreta embebida en el código | Justificable: solo se usa si `DEBUG=True`; en producción el código lanza `ImproperlyConfigured` |
| `deploy/sonarqube/docker-compose.yml` | Credenciales de base de datos en claro | Justificable: base interna del escáner, su puerto no se publica al host |

### Demostrar la corrección del XSS (antes y después)

El XSS existió de verdad en este repositorio entre el 27 de noviembre y hoy,
pero la versión vulnerable **no quedó guardada** (el archivo `.bak` es la
versión anterior, la que renderizaba el servidor sin JavaScript). Si quieres
usar este hallazgo como el documentado de la actividad, hay que reproducirlo.

En `inventario/templates/inventario/activo_list.html`, dentro de `function
pintar(datos)`, reemplaza temporalmente el bloque `if/else` por la versión
vulnerable:

```javascript
    // VERSIÓN VULNERABLE - solo para capturar el hallazgo, revertir después
    if (!datos.results.length) {
      cuerpo.innerHTML = '<tr><td colspan="6" class="muted">Sin resultados.</td></tr>';
    } else {
      cuerpo.innerHTML = datos.results.map((a) => `
        <tr><td>${a.codigo}</td><td>${a.nombre}</td><td>${a.categoria || ""}</td>
            <td>${a.estado}</td><td>${a.horas_uso}</td><td>${a.tarifa_diaria}</td></tr>`).join("");
    }
```

Luego: ejecuta el paso 4 → captura el hallazgo en **Issues** (regla
*"DOM text should not be reinterpreted as HTML"*) → deshaz el cambio → vuelve
a ejecutar el paso 4 → captura que el hallazgo desapareció.

**Y verifica que la vulnerabilidad era real, no teórica:** con la versión
vulnerable puesta, crea un activo cuyo nombre sea
`<img src=x onerror="alert('XSS')">` y abre `/activos/`. Con el código
vulnerable salta la alerta; con el corregido el nombre se ve como texto. Esa
captura vale más que la del escáner, porque demuestra el impacto.

Si prefieres no tocar el código, los otros tres hallazgos de la tabla ya están
en el repositorio sin necesidad de modificar nada.

## 6. Limitación conocida (útil para la comparación SAST vs DAST)

El analizador de HTML/JavaScript no entiende la sintaxis de plantillas de
Django (`{% if %}`, `{{ variable }}`). En `activo_list.html` puede saltarse
parte del `<script>` o reportar errores de sintaxis que no son reales. Es un
ejemplo concreto de por qué el análisis estático solo ve el código fuente tal
como está escrito, y no lo que el servidor termina enviando al navegador —
que es justamente lo que sí observa ZAP.
