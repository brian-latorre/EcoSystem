# EcoSystem · Guía técnica del Sprint 3

Esta guía describe el código de esta rama. Los precios y multiplicadores son valores de las semillas de demostración. Una instalación puede tener otros valores.

## Arquitectura y recorrido de una petición

[FastAPI](../app/main.py) sirve los portales desde `/app` y registra los routers bajo `/api/v1` por defecto. Los portales HTML y JavaScript usan Tailwind para la presentación y Leaflet para los mapas. En los endpoints protegidos, el navegador envía el JWT en la cabecera `Authorization: Bearer …`. El backend valida la identidad y los roles aunque el portal oculte botones.

```mermaid
flowchart LR
    UI["Portal web"] -->|HTTP| R["Router y esquemas Pydantic"]
    R -->|Calibración| S["ContainerThresholdService"]
    R -->|Listado| C["ContainerRepository"]
    S -->|Edición general| C
    S -->|Umbrales y votos| DB[("PostgreSQL y PostGIS")]
    C --> DB
    R -->|Canje| E["RewardService"]
    E --> W["RewardRepository"]
    W --> DB
    R -->|Denuncia| D["Servicio de denuncias"]
    D --> M["Pillow y repositorio de imágenes"]
    M -->|Metadatos| DB
    M -->|WebP| V["Directorio de evidencias"]
    D -->|Denuncia vía repositorio| DB
```

Las cuatro responsabilidades son HTTP, reglas de aplicación, modelos del dominio y persistencia o integración. Los modelos SQLAlchemy también describen las tablas. La separación varía por operación. Por ejemplo, el listado consulta el repositorio directamente y el servicio de umbrales usa una sesión SQLAlchemy para bloquear el contenedor.

[Configuración](../app/core/config.py) centraliza los parámetros. [Base de datos](../app/core/database.py) define la sesión que FastAPI entrega por dependencia y cierra al acabar la petición. El arranque inicializa PostGIS, crea tablas faltantes e intenta dos ajustes de compatibilidad para la URL de evidencia y el umbral individual. La migración de fotos antiguas es independiente.

## Modelos de datos

### Relaciones conceptuales y claves físicas

Una persona puede registrar paquetes y denuncias, ganar puntos y canjear premios. Un contenedor acumula votos y genera eventos de llenado. El siguiente diagrama muestra **solo las claves foráneas declaradas** en los modelos. Cada línea une una fila de origen con cero o muchas filas dependientes.

```mermaid
erDiagram
    containers ||--o{ container_citizen_reports : container_id
    containers ||--o{ container_full_events : container_id
    users ||--o{ reward_redemptions : user_id
    reward_items ||--o{ reward_redemptions : reward_id
    users ||--o{ wallet_transactions : user_id
```

### Modelo lógico y restricciones

| Módulo | Tablas y reglas |
| --- | --- |
| [Identidad](../app/modules/auth/models.py) | `users` conserva correo único, hash de contraseña, rol, estado y saldo actual. |
| [Contenedores](../app/modules/containers/models.py) | `containers` conserva contador, estado y umbral opcional. En `container_citizen_reports`, la restricción `uq_container_citizen_vote` evita repetir la pareja contenedor y ciudadano. `container_full_events` registra el paso a lleno. `district_boundaries` identifica el distrito por ubigeo único. |
| [Drop & Go](../app/modules/drop_and_go/models.py) y [planta](../app/modules/plant/models.py) | `drop_and_go_requests` y `plant_processing_records` comparten un código de paquete único en cada tabla. Así se identifica como máximo un procesamiento por código. `citizen_alert_notifications` guarda avisos por ciudadano. |
| [Gobernanza](../app/modules/governance/models.py) | `system_parameter_policies` almacena parámetros por clave. `material_point_multipliers` define puntos y CO₂ por kilogramo según material. |
| [Denuncias](../app/modules/waste_reports/models.py) | `abandoned_waste_reports` guarda ubicación y URL de evidencia. En `waste_report_images`, tanto la ruta como el hash son únicos. Varias denuncias pueden reutilizar una foto. |
| [Economía](../app/modules/rewards/models.py) | `reward_items` exige costo positivo y stock no negativo. `reward_redemptions` conserva cupón único, estado y costo al canjear. `wallet_transactions` conserva variación, saldo posterior y referencia. |

Las asociaciones por `citizen_id`, código de paquete, URL de foto y referencia del movimiento dependen de la aplicación. No tienen las garantías de una clave foránea. El saldo y el contador son valores acumulados que permiten lecturas rápidas. Por eso deben actualizarse junto con su movimiento o voto.

### Datos espaciales

Contenedores y denuncias usan `Geography(POINT, 4326)`. Los límites usan `Geometry(MULTIPOLYGON, 4326)` con índice espacial declarado. El [repositorio](../app/modules/containers/repository.py) construye puntos en orden longitud, latitud. `ST_Covers` admite ubicaciones en el borde distrital y `ST_DWithin` filtra por radio en metros sobre geografía.

## Calibración de contenedores

En [admin.html](../frontend/admin.html), abre **Contenedores y Políticas** como ADMIN o **Contenedores** como COORDINADOR. Busca por código, nombre o dirección. El filtro se aplica a la lista descargada y conserva la búsqueda al guardar. Los contenedores inactivos tienen la edición deshabilitada.

| Operación bajo `/api/v1` | Permiso | Efecto |
| --- | --- | --- |
| `PATCH /containers/{id}/threshold` | ADMIN y COORDINADOR | `{"report_threshold": 2}` fija el valor. Enviar `null` en ese campo restaura la herencia. |
| `PUT /governance/policies/parameters/DEFAULT_CONTAINER_REPORT_THRESHOLD` | ADMIN | Guarda el número de reportes en `param_value` junto con `description`. |
| `PUT /containers/{id}` | ADMIN, COORDINADOR y SUPERVISOR | Omitir el campo conserva el umbral. SUPERVISOR no puede incluirlo al crear ni editar. |

El [servicio](../app/modules/containers/service.py) busca primero el valor individual, luego la política global válida y finalmente la configuración de la API, cuyo valor predeterminado es 3. El editor admite enteros de 1 a 50. El PATCH requiere el campo explícito. Un cuerpo vacío recibe 422 y un contenedor inactivo o inexistente recibe 404.

**Ejemplo.** Con política global 5 y umbral propio 2, dos vecinos distintos bastan para marcar el contenedor como `LLENO`. Si ya hay dos votos y se reduce el umbral individual a 2, la edición cambia el estado y registra `container.full` en la misma transacción. Elevar el umbral después no lo vacía. Cambiar la política global no recorre todos los contenedores. Se consulta al resolver el umbral en el siguiente reporte o recalibración individual.

## Evidencias fotográficas

1. El [servicio de denuncias](../app/modules/waste_reports/service.py) recibe la foto como URI de datos. [Pillow](../app/core/media.py) verifica que el formato real coincida con el MIME declarado para JPEG, PNG o WebP. El límite de entrada es 5 MiB decodificados y 25 millones de píxeles. Se rechazan animaciones.
2. SHA-256 se calcula sobre los bytes originales. Dos archivos visualmente iguales con distinta codificación pueden tener hashes diferentes.
3. Se corrige la orientación EXIF y se conserva la proporción dentro de 1280 × 1280 píxeles. La salida es WebP con calidad 80 y sin EXIF. El ahorro depende de la imagen de origen.
4. El [repositorio de imágenes](../app/modules/waste_reports/media_repository.py) reutiliza el hash existente o guarda un archivo con UUIDv4 hexadecimal y extensión `.webp`. Registra ruta relativa, hash, MIME, bytes de salida, ancho, alto y fecha. La denuncia guarda la URL del endpoint.
5. [GET /api/v1/waste-reports/images/{filename}](../app/modules/waste_reports/router.py) exige JWT, nombre válido, metadatos, denuncia asociada y archivo existente. ADMIN y COORDINADOR pueden consultar las evidencias vinculadas. Para otros usuarios debe existir una denuncia vinculada pendiente o propia.

El directorio local predeterminado es `storage/uploads`. El [migrador](../scripts/migrate_waste_report_images.py) permite revisar evidencias antiguas sin aplicar cambios. La opción `--apply` escribe archivos y confirma cada denuncia por separado. El almacenamiento físico y PostgreSQL tienen ciclos de persistencia independientes. Una restauración completa requiere copias compatibles de ambos.

## EcoPuntos y recompensas

[Planta](../app/modules/plant/service.py) exige un paquete recolectado y verifica el material y el peso. El [evaluador](../app/modules/plant/evaluators.py) asigna cero a material contaminado o rechazado. Para reciclables calcula `max(0, round(kg × puntos_por_kg))`. Se usa el multiplicador activo y, si falta, el valor predeterminado del material.

| Semilla de material | EcoPuntos/kg | Kg para una bolsa de 40 puntos sin depender del redondeo |
| --- | ---: | ---: |
| Plástico | 5 | 8 |
| Papel | 3 | 13,34 |
| Vidrio | 2 | 20 |
| Metal | 8 | 5 |

El [catálogo inicial](../app/modules/rewards/seed.py) incluye bolsa (40), planta (60), descuento cultural (75), transporte (90), kit de compostaje (120) y descuento en arbitrios (200). Con los [multiplicadores iniciales](../app/modules/governance/seed.py), 8 kg de plástico limpio acreditan 40 puntos. Si el saldo inicial era cero, canjear una bolsa deja cero puntos y descuenta una unidad de stock.

- **Crédito.** El [repositorio de planta](../app/modules/plant/repository.py) bloquea el paquete durante el procesamiento y la fila del ciudadano al actualizar el saldo. Guarda pesaje, estado y saldo en el mismo commit. Solo genera un crédito si los puntos son positivos.
- **Canje.** El [servicio](../app/modules/rewards/service.py) bloquea primero al usuario y después al premio. Comprueba actividad, stock y saldo. El [repositorio](../app/modules/rewards/repository.py) descuenta puntos y existencias, registra el débito y emite un cupón `ECO-CANJE-` con 16 caracteres hexadecimales. Un error revierte la transacción. La restricción única evita confirmar códigos duplicados.
- **Entrega.** ADMIN, COORDINADOR o SUPERVISOR valida el cupón. La fila se bloquea antes de pasar de `EMITIDO` a `ENTREGADO`. Un segundo uso recibe 409.

El [portal ciudadano](../frontend/ciudadano.html) usa `GET /api/v1/rewards/catalog`, `GET /api/v1/rewards/wallet/me` y `POST /api/v1/rewards/redeem`. El catálogo activo es público. La billetera y el canje requieren rol CIUDADANO y toman la identidad del JWT. La billetera devuelve saldo, movimientos e historial de canjes.

## Docker y operación

```mermaid
flowchart LR
    Web["Navegador"] -->|HTTP 8000 por defecto| API["api · Uvicorn"]
    API -->|db:5432| DB["db · PostGIS 16-3.4"]
    Local["Cliente local"] -->|127.0.0.1 y POSTGRES_PORT| DB
    DB --> PG[("postgis_data")]
    API --> UP[("uploads_data")]
```

El [Dockerfile](../Dockerfile) parte de Python 3.12 slim, instala dependencias, prepara el directorio de evidencias y ejecuta Uvicorn como `appuser`. Su comprobación de salud consulta `/health`. [Compose](../docker-compose.yml) conecta los dos servicios por el puente `ecosystem_net`, aplica `no-new-privileges` y espera a que `pg_isready` confirme la disponibilidad de la base.

| Recurso | Configuración |
| --- | --- |
| API | `API_PORT` publica el puerto interno 8000. `/docs` expone OpenAPI y `/app/index.html` abre el portal. |
| Base | La API usa `db:5432`. Desde el equipo anfitrión se usa `127.0.0.1` y `POSTGRES_PORT` (5432 por defecto). |
| Persistencia | `postgis_data` se monta en `/var/lib/postgresql/data` y `uploads_data` en `/code/storage/uploads`, igual que `MEDIA_UPLOAD_DIR` en la API. |
| Configuración | Revisar `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `JWT_SECRET_KEY` y `CORS_ORIGINS` antes de desplegar. Mantener los secretos fuera de Git. `ENABLE_DEMO_SEED` está desactivado por defecto en Compose. |

Para inspeccionar la configuración sin levantar servicios, usar `docker compose config --quiet`. Para una instalación ya iniciada, consultar `docker compose ps` y `docker compose logs --tail 50 api`. El Compose revisado no incorpora Caddy ni terminación TLS. La disponibilidad de HTTPS en una VPS debe verificarse por separado.

## Evidencia de pruebas

- [Prioridad, límites y permisos](../tests/test_container_threshold_override.py) y [edición general con PostGIS](../tests/containers/test_container_crud.py).
- [Procesamiento de fotos](../tests/test_media.py), [deduplicación](../tests/test_media_repository.py) y [acceso a evidencias](../tests/test_waste_reports.py).
- [Créditos de planta](../tests/test_plant_factory.py), [billetera](../tests/test_rewards.py) y [concurrencia en PostgreSQL](../tests/test_rewards_concurrency.py).

La suite completa requiere `ecosystem_test_db` con PostGIS y permisos para crear esquemas temporales. Las pruebas de concurrencia usan sesiones independientes. SQLite en memoria se utiliza en otras pruebas aisladas y no reproduce los bloqueos de PostgreSQL.
