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
- `feedback`: Registro abierto de incidencias y apreciaciones UAT en vivo y bandeja de resolución administrativa.

---

## Ejecución Local con Docker Compose

1. Copia el archivo de entorno y ajusta tus variables si es necesario:
   ```bash
   cp .env.example .env
   ```
2. Levanta PostgreSQL + PostGIS 16-3.4 y la API FastAPI + Frontend estático:
   ```bash
   docker compose up --build -d
   ```
3. Verifica salud y accede al portal:
   - Healthcheck: `http://127.0.0.1:8000/health`
   - Documentación OpenAPI: `http://127.0.0.1:8000/docs`
   - Portal web: `http://127.0.0.1:8000/app/index.html`

> Para cargar los datos semilla de demostración al iniciar en Docker, define `ENABLE_DEMO_SEED=true` en `.env`.

---

## Ejecución de Pruebas (`pytest`)

Activa el entorno virtual e instala dependencias si aún no lo hiciste:

```bash
python -m venv venv
# Windows PowerShell: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

- **Suite unitaria e integración (sin requerir PostgreSQL local):**
  ```bash
  pytest -v --ignore=tests/containers --ignore=tests/test_waste_reports.py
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

## Documentación Adicional

- [Modelo de Datos y Arquitectura](docs/MODELO_DATOS_Y_ARQUITECTURA.md)
- [Brochure Ejecutivo Imprimible (A4)](docs/brochure_ecosystem.html)
