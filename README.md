# EcoSystem — Plataforma de Reciclaje Urbano y Logística Municipal (Rímac)

Sistema web geoespacial para la gestión integral de puntos de reciclaje, recolección optimizada por demanda (TSP sobre red vial real), trazabilidad Drop & Go, pesaje en planta con acreditación asíncrona de EcoPuntos y fiscalización ambiental en el distrito del Rímac.

---

## Arquitectura en 4 Capas

Cada módulo en `app/modules/` sigue una arquitectura cerrada:

```text
router.py (Presentación / HTTP + RBAC)
   └─▶ service.py (Aplicación / Reglas de negocio y patrones)
          └─▶ models.py + interfaces ABC (Dominio)
                 └─▶ repository.py / adapters.py (Infraestructura / PostGIS / HTTP)
```

Módulos activos:
- `auth`: Registro vecinal, login JWT y guardas RBAC (`CIUDADANO`, `CONDUCTOR`, `OPERARIO`, `ADMIN`, `COORDINADOR`, `SUPERVISOR`).
- `containers`: CRUD geoespacial PostGIS, validación de límite distrital del Rímac (`ST_Covers`), búsqueda por radio (`ST_DWithin`), umbrales dinámicos (global e individual) y votación ciudadana sin duplicados.
- `routing`: Motor TSP con estrategias intercambiables (`haversine`, `road` OSRM/ORS, `two_opt`), bloqueos viales con desvío automático y fallback geodésico resiliente.
- `drop_and_go`: Generación de códigos de bolsa (`ECO-2026-XXXX`), alertas por sector mediante Observer + Decorator.
- `plant`: Recepción, pesaje verificado, detección de contaminación (Factory Method + Flyweight) y acreditación de EcoPuntos.
- `governance`: Administración de políticas dinámicas (umbral por defecto, multiplicadores por material) y nómina de personal operativo.
- `waste_reports`: Denuncias georreferenciadas de residuos en vía pública dentro del Rímac.
- `feedback`: Registro abierto de incidencias y apreciaciones de usuario y bandeja de resolución administrativa.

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
  pytest -v --ignore=tests/containers --ignore=tests/test_waste_reports.py --ignore=tests/test_integration_harmony.py --ignore=tests/test_governance_staff.py
  ```
- **Suite completa (requiere PostgreSQL/PostGIS activo con base `ecosystem_test_db`):**
  ```bash
  pytest -v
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

> La documentación técnica extendida (modelo de datos, arquitectura y guías operativas) se mantiene en **BookStack**.
