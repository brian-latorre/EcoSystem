import json
from pathlib import Path
from sqlalchemy import select, text
from geoalchemy2.elements import WKTElement
from app.core.database import SessionLocal
from app.modules.containers.models import Container, ContainerCitizenReport

DEMO_PRIOR_REPORTER_BASE_ID = 900000

# Datos de semilla para contenedores en RIMAC
RIMAC_SEED_CONTAINERS = [
    {
        "code": "CONT-RIMAC-01",
        "name": "Acopio Alameda de los Descalzos",
        "address": "Alameda de los Descalzos cdra. 1",
        "lat": -12.0365,
        "lon": -77.0241,
        "status": "LLENO",
        "reports": 3
    },
    {
        "code": "CONT-RIMAC-02",
        "name": "Punto Verde Jr. Trujillo",
        "address": "Jr. Trujillo cdra. 4",
        "lat": -12.0392,
        "lon": -77.0289,
        "status": "LLENO",
        "reports": 4
    },
    {
        "code": "CONT-RIMAC-03",
        "name": "Acopio Parque del Maestro",
        "address": "Av. Samuel Alcázar cdra. 6",
        "lat": -12.0271,
        "lon": -77.0315,
        "status": "LLENO",
        "reports": 3
    },
    {
        "code": "CONT-RIMAC-04",
        "name": "Contenedor Paseo de Aguas",
        "address": "Jr. Hualgayoc cdra. 3",
        "lat": -12.0348,
        "lon": -77.0232,
        "status": "DISPONIBLE",
        "reports": 2
    },
    {
        "code": "CONT-RIMAC-05",
        "name": "Punto Limpio Av. Tarapacá",
        "address": "Av. Tarapacá cdra. 8",
        "lat": -12.0294,
        "lon": -77.0342,
        "status": "DISPONIBLE",
        "reports": 0
    },
    {
        "code": "CONT-RIMAC-06",
        "name": "Acopio Caquetá - Próceres",
        "address": "Av. Caquetá cdra. 2",
        "lat": -12.0322,
        "lon": -77.0381,
        "status": "LLENO",
        "reports": 5
    }
]

def seed_rimac_boundary(db):
    geojson_path = Path(__file__).resolve().parents[3] / "data" / "geo" / "rimac.geojson"
    if not geojson_path.exists():
        return
    with open(geojson_path, "r", encoding="utf-8-sig") as file:
        data = json.load(file)
    features = data.get("features", [])
    if not features:
        return
    geometry_json = json.dumps(features[0]["geometry"])
    db.execute(
        text(
            """
            INSERT INTO district_boundaries (ubigeo, name, geom)
            VALUES (
                '150128',
                'RIMAC',
                ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(:geometry), 4326))
            )
            ON CONFLICT (ubigeo)
            DO UPDATE SET
                name = EXCLUDED.name,
                geom = EXCLUDED.geom
            """
        ),
        {"geometry": geometry_json},
    )


def _seed_prior_reports(db, container_id: int, reports_count: int) -> None:
    if reports_count <= 0:
        return
    for idx in range(1, reports_count + 1):
        sentinel_citizen_id = DEMO_PRIOR_REPORTER_BASE_ID + idx
        existing_vote = db.scalar(
            select(ContainerCitizenReport.id).where(
                ContainerCitizenReport.container_id == container_id,
                ContainerCitizenReport.citizen_id == sentinel_citizen_id,
            )
        )
        if existing_vote is None:
            db.add(
                ContainerCitizenReport(
                    container_id=container_id,
                    citizen_id=sentinel_citizen_id,
                )
            )


def run_seed():
    db = SessionLocal()
    created = 0
    skipped = 0

    try:
        is_postgres = db.bind is not None and db.bind.dialect.name == "postgresql"
        if is_postgres:
            seed_rimac_boundary(db)
        for item in RIMAC_SEED_CONTAINERS:
            if is_postgres:
                existing = db.scalar(
                    select(Container).where(
                        Container.code == item["code"]
                    )
                )
            else:
                existing = db.execute(
                    text("SELECT id FROM containers WHERE code = :code"),
                    {"code": item["code"]},
                ).first()

            if existing:
                skipped += 1
                print(f"Omitido: {item['code']}")
                continue

            if is_postgres:
                container = Container(
                    code=item["code"],
                    name=item["name"],
                    address=item["address"],
                    latitude=item["lat"],
                    longitude=item["lon"],
                    geom=WKTElement(
                        f"POINT({item['lon']} {item['lat']})",
                        srid=4326
                    ),
                    status=item["status"],
                    current_reports_count=item["reports"],
                    capacity_kg=150.0
                )
                db.add(container)
                db.flush()
                if item["status"] == "DISPONIBLE" and item["reports"] > 0:
                    _seed_prior_reports(db, container.id, item["reports"])
            else:
                db.execute(
                    text(
                        """
                        INSERT INTO containers
                            (code, name, address, latitude, longitude, geom, status, current_reports_count, capacity_kg)
                        VALUES
                            (:code, :name, :address, :lat, :lon, :geom, :status, :reports, 150.0)
                        """
                    ),
                    {
                        "code": item["code"],
                        "name": item["name"],
                        "address": item["address"],
                        "lat": item["lat"],
                        "lon": item["lon"],
                        "geom": f"POINT({item['lon']} {item['lat']})",
                        "status": item["status"],
                        "reports": item["reports"],
                    },
                )
                if item["status"] == "DISPONIBLE" and item["reports"] > 0:
                    container_id = db.execute(
                        text("SELECT id FROM containers WHERE code = :code"),
                        {"code": item["code"]},
                    ).scalar_one()
                    _seed_prior_reports(db, container_id, item["reports"])
            created += 1

        db.commit()

        print(f"Contenedores creados: {created}")
        print(f"Contenedores existentes: {skipped}")

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()

if __name__ == "__main__":
    run_seed()