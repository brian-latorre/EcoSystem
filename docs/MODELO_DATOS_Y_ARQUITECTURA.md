# Modelo de Datos y Arquitectura Técnica — EcoSystem

## 1. Arquitectura Cerrada en 4 Capas

Cada módulo en `app/modules/<modulo>/` respeta estrictamente la separación de responsabilidades:

1. **Presentación (`router.py` / `schemas.py`)**: Expone endpoints REST bajo `/api/v1`, valida entradas/salidas con Pydantic v2, aplica guardas JWT/RBAC (`app/modules/auth/dependencies.py`) y traduce excepciones de dominio a códigos HTTP (`401`, `403`, `404`, `409`, `422`).
2. **Aplicación (`service.py`)**: Orquesta casos de uso, reglas de negocio, umbrales dinámicos y patrones de comportamiento (Strategy, Observer, Factory Method, Decorator).
3. **Dominio (`models.py` e interfaces `ABC`)**: Define entidades SQLAlchemy 2.0, objetos de valor (`GeoNode`, `RoutePlan`) y puertos/contratos (`IRoutingStrategy`, `IExternalDistancePort`, `ICollectionObserver`, `INotifier`, `IMaterialRewardEvaluator`).
4. **Infraestructura (`repository.py` / `adapters.py` / `seed.py`)**: Encapsula consultas SQLAlchemy, operaciones espaciales PostGIS y clientes HTTP externos (OSRM / OpenRouteService).

---

## 2. Diagrama Entidad-Relación (13 Tablas Reales)

```mermaid
erDiagram
    users {
        int id PK
        varchar full_name
        varchar email UK
        varchar password_hash
        varchar role
        varchar zone_sector
        int eco_points_balance
        bool is_active
    }

    containers {
        int id PK
        varchar code UK
        varchar name
        varchar address
        float latitude
        float longitude
        geography geom "POINT 4326 GiST"
        varchar status
        int current_reports_count
        float capacity_kg
        int report_threshold "nullable"
    }

    container_citizen_reports {
        int id PK
        int container_id FK
        int citizen_id "UK con container_id"
        datetime created_at
    }

    container_full_events {
        int id PK
        int container_id FK
        varchar event_type
        datetime created_at
        datetime processed_at "nullable"
    }

    district_boundaries {
        int id PK
        varchar ubigeo UK
        varchar name
        geometry geom "MULTIPOLYGON 4326 GiST"
    }

    drop_and_go_requests {
        int id PK
        varchar package_code UK
        int citizen_id
        varchar container_code
        varchar material_type
        varchar weight_range_declared
        varchar zone_sector
        varchar status
        datetime created_at
    }

    citizen_alert_notifications {
        int id PK
        int citizen_id
        varchar title
        varchar message
        varchar channel
        datetime created_at
    }

    system_parameter_policies {
        int id PK
        varchar param_key UK
        float param_value
        varchar unit
        varchar description
    }

    material_point_multipliers {
        int id PK
        varchar material_type UK
        int points_per_kg
        float co2_saved_per_kg
        bool is_active
    }

    plant_processing_records {
        int id PK
        varchar package_code UK
        int citizen_id
        int operator_id
        varchar declared_material
        varchar verified_material
        float verified_weight_kg
        int points_awarded
        float co2_saved_kg
        bool is_contaminated
        varchar observations
        datetime processed_at
    }

    road_blockages {
        int id PK
        varchar label
        float latitude
        float longitude
        float radius_m
        bool is_active
        datetime created_at
    }

    abandoned_waste_reports {
        int id PK
        int citizen_id
        varchar description
        text photo_evidence_url
        varchar address_reference
        float latitude
        float longitude
        geography geom "POINT 4326 GiST"
        varchar status
        datetime created_at
    }

    user_feedback_reports {
        int id PK
        varchar evaluator_name
        varchar evaluator_team "nullable"
        varchar role_tested
        varchar category
        int rating
        varchar module_affected
        varchar description
        varchar status
        datetime created_at
    }

    containers ||--o{ container_citizen_reports : "recibe votos (uq_container_citizen_vote)"
    containers ||--o{ container_full_events : "emite eventos"
    users ||--o{ container_citizen_reports : "citizen_id"
    users ||--o{ drop_and_go_requests : "citizen_id"
    users ||--o{ citizen_alert_notifications : "citizen_id"
    users ||--o{ plant_processing_records : "citizen_id / operator_id"
    users ||--o{ abandoned_waste_reports : "citizen_id"
    containers ||--o{ drop_and_go_requests : "container_code"
    drop_and_go_requests ||--o| plant_processing_records : "package_code"
```

### Restricciones Clave
- `container_citizen_reports`: `UniqueConstraint("container_id", "citizen_id", name="uq_container_citizen_vote")` impide que un mismo ciudadano vote dos veces por el mismo contenedor antes de su vaciado.
- `containers.report_threshold`: entero opcional por contenedor (`1..50`). Si es `NULL`, hereda `DEFAULT_CONTAINER_REPORT_THRESHOLD` de `system_parameter_policies`.
- `plant_processing_records.package_code`: único (`unique=True`) para garantizar procesamiento idempotente en planta y evitar doble acreditación de puntos.

---

## 3. Diseño Geoespacial en PostGIS

1. **`Geography(POINT, 4326)` vs `Geometry(MULTIPOLYGON, 4326)`**:
   - `containers.geom` y `abandoned_waste_reports.geom` usan `Geography(POINT, 4326)`. En PostGIS, el tipo `Geography` calcula distancias sobre el esferoide WGS84 directamente en **metros**, sin requerir reproyección manual a UTM.
   - `district_boundaries.geom` usa `Geometry(MULTIPOLYGON, 4326)` para almacenar el polígono oficial del distrito del Rímac (`ubigeo = '150128'`, cargado desde `data/geo/rimac.geojson`).
2. **Índices Espaciales GiST**:
   - GeoAlchemy2 crea índices GiST (`spatial_index=True` por defecto) sobre las columnas `geom`, permitiendo filtrar candidatos en tiempo sublineal antes de evaluar geometría exacta.
3. **Consultas Espaciales Implementadas**:
   - **`ST_DWithin(Container.geom, ref_point, radius_m)`** (`app/modules/containers/repository.py`): busca contenedores activos dentro de un radio exacto en metros usando el índice GiST.
   - **`ST_Covers(DistrictBoundary.geom, point)`** (`app/modules/containers/repository.py`): verifica que tanto contenedores nuevos como denuncias de basura abandonada (`waste_reports`) pertenezcan al polígono del Rímac.

---

## 4. Patrones de Diseño Implementados

| Patrón | Tipo | Módulo | Archivo | Clases / Interfaces Reales |
| :--- | :--- | :--- | :--- | :--- |
| **Strategy** | Comportamiento | `routing` | `app/modules/routing/strategies.py` | `IRoutingStrategy`, `NearestNeighborTSPStrategy`, `RoadNetworkAdapterTSPStrategy`, `TwoOptTSPStrategy`, `RoutePlannerContext` |
| **Adapter** | Estructural | `routing` | `app/modules/routing/adapters.py` | `IExternalDistancePort`, `OSRMRoadRoutingClient`, `OpenRouteServiceGeoJSONClient`, `OpenRouteServiceAdapter` |
| **Adapter** | Estructural | `containers` | `app/modules/containers/adapters.py` | `GeoJsonContainerAdapter` |
| **Flyweight** | Estructural | `containers` | `app/modules/containers/flyweight.py` | `ContainerVisualFlyweight`, `ContainerFlyweightFactory` |
| **Flyweight** | Estructural | `plant` | `app/modules/plant/flyweight.py` | `MaterialSpecFlyweight`, `MaterialFlyweightFactory` |
| **Observer** | Comportamiento | `drop_and_go` | `app/modules/drop_and_go/observers.py` | `ICollectionObserver`, `CollectionEventSubject`, `ContainerCounterResetObserver`, `PackageStatusCollectedObserver`, `CitizenSectorAlertObserver` |
| **Decorator** | Estructural | `drop_and_go` | `app/modules/drop_and_go/notifiers.py` | `INotifier`, `InAppDatabaseNotifier`, `NotifierDecorator`, `WebPushBannerDecorator`, `EmailAuditDecorator` |
| **Factory Method** | Creacional | `plant` | `app/modules/plant/evaluators.py` | `IMaterialRewardEvaluator`, `RecyclableMaterialEvaluator`, `ContaminatedRejectedEvaluator`, `MaterialEvaluatorFactory` |
| **Repository** | Arquitectura | Todos los módulos | `app/modules/*/repository.py` | `UserRepository`, `ContainerRepository`, `RoutingContainerRepository`, `DropAndGoRepository`, `GovernancePolicyRepository`, `GovernanceStaffRepository`, `PlantRepository`, `WasteReportRepository`, `FeedbackRepository` |
