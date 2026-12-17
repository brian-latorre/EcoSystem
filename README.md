# EcoSystem — Plataforma de Reciclaje Urbano y Logística Municipal (Rímac)

Sistema web geoespacial para la gestión integral de puntos de reciclaje, recolección optimizada por demanda (TSP sobre red vial real), trazabilidad Drop & Go, pesaje en planta con acreditación transaccional de EcoPuntos y fiscalización ambiental en el distrito del Rímac.

---

## Arquitectura y documentación

La [guía técnica del Sprint 3](docs/GUIA_TECNICA_SPRINT_3.md) describe las capas, el modelo relacional y espacial, la calibración, las fotografías, los EcoPuntos y los volúmenes Docker. Incluye diagramas y enlaces al código y a las pruebas.

FastAPI publica los portales en `/app` y la API bajo `/api/v1`. Los routers validan las peticiones con Pydantic y aplican las dependencias de acceso. Los servicios coordinan las reglas de negocio. Los modelos SQLAlchemy describen los datos y los repositorios y adaptadores gestionan la persistencia y las integraciones.

Módulos activos:
- `auth`: Registro vecinal, login JWT y guardas RBAC (`CIUDADANO`, `CONDUCTOR`, `OPERARIO`, `ADMIN`, `COORDINADOR`, `SUPERVISOR`).
- `containers`: CRUD geoespacial PostGIS, validación de límite distrital del Rímac (`ST_Covers`), búsqueda por radio (`ST_DWithin`), umbrales dinámicos (global e individual) y votación ciudadana sin duplicados.
- `routing`: planificación por vecino más cercano, red vial y 2-opt, con adaptadores para OSRM y OpenRouteService.
- `drop_and_go`: Generación de códigos de bolsa (`ECO-2026-XXXX`), alertas por sector mediante Observer + Decorator.
- `plant`: Recepción, pesaje verificado, detección de contaminación (Factory Method + Flyweight) y acreditación de EcoPuntos.
- `governance`: Administración de políticas dinámicas (umbral por defecto, multiplicadores por material) y nómina de personal operativo.
- `waste_reports`: Denuncias georreferenciadas de residuos en vía pública dentro del Rímac.
- `rewards`: catálogo, saldo individual, movimientos, canjes y validación de cupones.

---

## Ejecución Local (Docker Compose o Uvicorn)

### Opción 1: Docker Compose (PostgreSQL + PostGIS + API)

1. Copia el archivo de entorno y ajusta tus variables si es necesario:
   ```bash
   cp .env.example .env
   ```
2. Levanta PostgreSQL + PostGIS 16-3.4 y la API FastAPI + Frontend estático:
   ```bash
   docker compose up --build -d
   ```

### Opción 2: Entorno local con `uvicorn`

```bash
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Accesos locales:
- Healthcheck: `http://127.0.0.1:8000/health`
- Documentación OpenAPI: `http://127.0.0.1:8000/docs`
- Portal web: `http://127.0.0.1:8000/app/index.html`

> Para cargar los datos semilla de demostración al iniciar, define `ENABLE_DEMO_SEED=true` en `.env`.

---

## Ejecución de Pruebas (`pytest`)

- **Suite unitaria e integración (sin requerir PostgreSQL local):**
  ```bash
  pytest -v --ignore=tests/test_rewards_concurrency.py --ignore=tests/containers --ignore=tests/test_waste_reports.py --ignore=tests/test_integration_harmony.py --ignore=tests/test_governance_staff.py
  ```
- **Suite completa (requiere PostgreSQL/PostGIS activo; crea automáticamente la base `ecosystem_test_db` si no existe):**
  ```bash
  # Configura DATABASE_URL para que apunte a ecosystem_test_db antes de ejecutar.
  python -m pytest -v
  ```

---

## Cuentas Demo (Entorno con `ENABLE_DEMO_SEED=true`)

Contraseña común para todas las cuentas de demostración: **`eco2026`**

| Rol | Portal | Correo (`@rimac.pe`) | Correo alternativo (`@gmail.com`) |
| :--- | :--- | :--- | :--- |
| Ciudadano | `index.html` → `ciudadano.html` | `ciudadano@rimac.pe` | `ciudadano@gmail.com` |
| Conductor | `acceso-personal.html` → `conductor.html` | `conductor@rimac.pe` | `conductor@gmail.com` |
| Operario | `acceso-personal.html` → `operario.html` | `operario@rimac.pe` | `operario@gmail.com` |
| Administrador | `acceso-personal.html` → `admin.html` | `admin@rimac.pe` | `admin@gmail.com` |

---

> La [guía técnica versionada](docs/GUIA_TECNICA_SPRINT_3.md) se puede consultar junto con el código de esta rama.
