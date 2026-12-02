# Control de Herramientas (Django + DRF + PostgreSQL)

Sistema para controlar el alquiler de herramientas y maquinaria ligera a subcontratistas.

- **Activos** con estado trazable: Disponible, En uso, Mantenimiento, Dado de baja (cada cambio queda en el historial).
- **Entrega y devolución** con firma digital simulada (canvas) del responsable de obra y cobro calculado por días iniciados.
- **Mantenimiento preventivo** por fecha límite y/o horas de uso; un activo con mantenimiento vencido no se puede entregar.
- Sesiones + permisos por grupo (Administrador, Bodega, Consulta).
- **API REST con JWT** en `/api/`. La pantalla de activos consume la API con `fetch()` y JSON.

## Local (Windows, PowerShell)
```powershell
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        # edita DB_PASSWORD (y crea la base "herramientas" en tu PostgreSQL)
python manage.py makemigrations inventario
python manage.py migrate
python manage.py crear_demo   # grupos, usuarios admin/bodega/consulta (clave cambiar123) y datos de ejemplo
python manage.py runserver
python manage.py test inventario inventario.tests_api
```
Subcontratistas y obras se administran desde `/admin/`.

## Despliegue
Ver `deploy/DESPLIEGUE_EC2.md`.

## API REST

Autenticación por **JWT** (`djangorestframework-simplejwt`). La sesión de Django
sigue funcionando para el navegador y para la API navegable en modo DEBUG.

| Método | Endpoint | Para qué |
|---|---|---|
| POST | `/api/token/` | usuario + contraseña → `access` + `refresh` |
| POST | `/api/token/refresh/` | renovar el `access` (rota el `refresh`) |
| POST | `/api/token/verify/` | comprobar si un token es válido |
| POST | `/api/token/session/` | token para el frontend, a partir de la sesión activa |
| POST | `/api/token/logout/` | revoca el `refresh` (lista negra) |

Recursos: `/api/activos/`, `/api/prestamos/`, `/api/planes/`,
`/api/subcontratistas/`, `/api/obras/`.

CRUD completo con DELETE en subcontratistas, obras y planes. `activos` no
acepta DELETE a propósito (se retira con `POST /api/activos/{id}/estado/` →
`BAJA`) para no perder el historial.

Códigos de respuesta: `200` ok · `201` creado · `204` eliminado ·
`400` validación · `401` sin token o token inválido · `403` sin permiso ·
`405` método no permitido · `409` conflicto (borrar algo que está en uso).

### Probar con curl
```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/token/ \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"cambiar123"}' | python -c "import sys,json;print(json.load(sys.stdin)['access'])")

curl -s http://localhost:8000/api/activos/ -H "Authorization: Bearer $TOKEN"
curl -i -X POST http://localhost:8000/api/subcontratistas/ \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"nombre":"Constructora Sur","rut":"12.345.678-5"}'
curl -i http://localhost:8000/api/activos/        # sin token -> 401
```

## Seguridad de contraseñas

`PASSWORD_HASHERS` usa **Argon2id** como primer hasher (ver `config/settings.py`).
Las contraseñas guardadas con PBKDF2 se re-escriben con Argon2 al siguiente login.

```bash
python manage.py mostrar_hash                      # demostración completa
python manage.py mostrar_hash --usuario admin --clave cambiar123
```
