import json
from pathlib import Path
import base64
from io import BytesIO
from PIL import Image
from sqlalchemy import select
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app.core.config import get_settings
from app.core.database import Base, get_db
from app.modules.auth.security import create_access_token
from app.modules.containers.models import DistrictBoundary
from app.modules.waste_reports.models import (
    AbandonedWasteReport,
    WasteReportImage
)
from app.modules.waste_reports.router import router as waste_router

# Configurar la base de datos aislada
settings = get_settings()

test_url = make_url(settings.DATABASE_URL).set(
    database="ecosystem_test_db"
)

if test_url.database != "ecosystem_test_db":
    raise RuntimeError("Base de datos de pruebas incorrecta")

test_engine = create_engine(
    test_url,
    pool_pre_ping=True
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine
)

# Crear aplicación independiente para pruebas
api_app = FastAPI()
api_app.include_router(
    waste_router,
    prefix="/api/v1"
)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

api_app.dependency_overrides[get_db] = override_get_db

# Preparar PostGIS y el distrito del Rímac
@pytest.fixture(scope="module", autouse=True)
def prepare_database():
    with test_engine.begin() as conn:
        conn.execute(
            text("CREATE EXTENSION IF NOT EXISTS postgis")
        )

    Base.metadata.create_all(
        bind=test_engine,
        tables=[
            DistrictBoundary.__table__,
            AbandonedWasteReport.__table__,
            WasteReportImage.__table__
        ]
    )

    root = Path(__file__).resolve().parents[1]
    geojson_path = root / "data" / "geo" / "rimac.geojson"

    with open(geojson_path, encoding="utf-8-sig") as file:
        geojson = json.load(file)

    features = geojson.get("features", [])

    if len(features) != 1:
        raise ValueError("GeoJSON del Rímac inválido")

    feature = features[0]

    if feature["properties"].get("IDDIST") != "150128":
        raise ValueError("El GeoJSON no corresponde al Rímac")

    geometry_json = json.dumps(feature["geometry"])

    with test_engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO district_boundaries
                    (ubigeo, name, geom)
                VALUES (
                    '150128',
                    'RIMAC',
                    ST_Multi(
                        ST_SetSRID(
                            ST_GeomFromGeoJSON(:geometry),
                            4326
                        )
                    )
                )
                ON CONFLICT (ubigeo)
                DO UPDATE SET
                    name = EXCLUDED.name,
                    geom = EXCLUDED.geom
            """),
            {"geometry": geometry_json}
        )

    yield
    test_engine.dispose()

# Limpiar la base de datos y el almacenamiento temporal antes y después de cada prueba
@pytest.fixture(autouse=True)
def clean_waste_reports(tmp_path, monkeypatch):

    monkeypatch.setattr(
        settings,
        "MEDIA_UPLOAD_DIR",
        str(tmp_path)
    )

    with test_engine.begin() as conn:
        conn.execute(
            text("""
                TRUNCATE TABLE
                    abandoned_waste_reports,
                    waste_report_images
                RESTART IDENTITY CASCADE
            """)
        )

    yield

    with test_engine.begin() as conn:
        conn.execute(
            text("""
                TRUNCATE TABLE
                    abandoned_waste_reports,
                    waste_report_images
                RESTART IDENTITY CASCADE
            """)
        )

@pytest.fixture
def client():
    citizen_token = create_access_token(101, "CIUDADANO", "vecino101@rimac.pe")
    with TestClient(
        api_app, headers={"Authorization": f"Bearer {citizen_token}"}
    ) as test_client:
        yield test_client


@pytest.fixture
def sample_report():

    buffer = BytesIO()
    Image.new(
        "RGB",
        (1600, 1200),
        "green"
    ).save(buffer, format="PNG")

    encoded = base64.b64encode(
        buffer.getvalue()
    ).decode("ascii")

    return {
        "citizen_id": 101,
        "description": "Bolsas de basura abandonadas",
        "photo_evidence_url": (
            f"data:image/png;base64,{encoded}"
        ),
        "address_reference": "Rímac, Lima",
        "latitude": -12.0251,
        "longitude": -77.0312
    }

# TEST 1: Crear denuncia
def test_create_waste_report(client, sample_report):
    response = client.post(
        "/api/v1/waste-reports/",
        json=sample_report
    )

    assert response.status_code == 201, response.text

    data = response.json()

    assert data["id"] > 0
    assert data["status"] == "PENDIENTE"
    assert data["description"] == sample_report["description"]

# TEST 2: Listar denuncias pendientes
def test_list_pending_reports(client, sample_report):
    create_response = client.post(
        "/api/v1/waste-reports/",
        json=sample_report
    )

    assert create_response.status_code == 201

    response = client.get(
        "/api/v1/waste-reports/pending"
    )

    assert response.status_code == 200

    reports = response.json()

    assert len(reports) == 1
    assert reports[0]["status"] == "PENDIENTE"

# TEST 3: Resolver una denuncia
def test_resolve_waste_report(client, sample_report):
    create_response = client.post(
        "/api/v1/waste-reports/",
        json=sample_report
    )

    assert create_response.status_code == 201

    report_id = create_response.json()["id"]

    admin_headers = {
        "Authorization": f"Bearer {create_access_token(1, 'ADMIN', 'admin@rimac.gob.pe')}"
    }
    response = client.patch(
        f"/api/v1/waste-reports/{report_id}/resolve",
        headers=admin_headers,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "ATENDIDA"

# TEST 4: Una denuncia atendida deja de estar pendiente
def test_resolved_report_not_pending(client, sample_report):
    create_response = client.post(
        "/api/v1/waste-reports/",
        json=sample_report
    )

    assert create_response.status_code == 201

    report_id = create_response.json()["id"]

    admin_headers = {
        "Authorization": f"Bearer {create_access_token(1, 'ADMIN', 'admin@rimac.gob.pe')}"
    }
    resolve_response = client.patch(
        f"/api/v1/waste-reports/{report_id}/resolve",
        headers=admin_headers,
    )

    assert resolve_response.status_code == 200

    pending_response = client.get(
        "/api/v1/waste-reports/pending"
    )

    assert pending_response.status_code == 200

    pending_ids = [
        report["id"]
        for report in pending_response.json()
    ]

    assert report_id not in pending_ids

# TEST 5: Rechazar denuncias fuera del Rimac
def test_reject_waste_report_outside_rimac(
    client,
    sample_report
):
    payload = sample_report.copy()

    payload["latitude"] = -12.1200
    payload["longitude"] = -77.0300

    response = client.post(
        "/api/v1/waste-reports/",
        json=payload
    )

    assert response.status_code == 422, response.text

    data = response.json()

    assert "detail" in data
    assert "dentro del" in data["detail"]

# TEST 6: Verificar que la imagen no se guarde como Base64
def test_waste_report_stores_image_path(client, sample_report):

    response = client.post(
        "/api/v1/waste-reports/",
        json=sample_report
    )

    assert response.status_code == 201, response.text

    photo_url = response.json()["photo_evidence_url"]

    assert photo_url.startswith(
        "/api/v1/waste-reports/images/"
    )

    assert photo_url.endswith(".webp")
    assert "base64" not in photo_url

    filename = photo_url.rsplit("/", 1)[1]

    with TestingSessionLocal() as db:

        image = db.scalar(
            select(WasteReportImage).where(
                WasteReportImage.file_path == filename
            )
        )

        assert image is not None
        assert image.mime_type == "image/webp"

        assert image.width == 1280
        assert image.size_bytes > 0

    assert (
        Path(settings.MEDIA_UPLOAD_DIR) / filename
    ).exists()


# TEST 7: Consultar la fotografía almacenada
def test_get_waste_report_image(client, sample_report):

    response = client.post(
        "/api/v1/waste-reports/",
        json=sample_report
    )

    assert response.status_code == 201

    photo_url = response.json()["photo_evidence_url"]

    image_response = client.get(photo_url)

    assert image_response.status_code == 200

    assert image_response.headers[
        "content-type"
    ].startswith("image/webp")

    with Image.open(BytesIO(image_response.content)) as image:
        assert image.format == "WEBP"


# TEST 8: Reutilizar una imagen en dos denuncias
def test_waste_reports_reuse_same_image(client, sample_report):

    first = client.post(
        "/api/v1/waste-reports/",
        json=sample_report
    )

    second = client.post(
        "/api/v1/waste-reports/",
        json=sample_report
    )

    assert first.status_code == 201
    assert second.status_code == 201

    assert first.json()["id"] != second.json()["id"]

    assert (
        first.json()["photo_evidence_url"]
        == second.json()["photo_evidence_url"]
    )

    with TestingSessionLocal() as db:
        images = db.scalars(
            select(WasteReportImage)
        ).all()

        assert len(images) == 1

    assert len(
        list(Path(settings.MEDIA_UPLOAD_DIR).glob("*.webp"))
    ) == 1


# TEST 9: Rechazar imágenes falsas
def test_reject_invalid_waste_report_image(client, sample_report):

    payload = sample_report.copy()

    payload["photo_evidence_url"] = (
        "data:image/jpeg;base64,abc"
    )

    response = client.post(
        "/api/v1/waste-reports/",
        json=payload
    )

    assert response.status_code == 422


# TEST 10: Rechazar acceso a imágenes sin JWT
def test_image_requires_authentication(client, sample_report):

    response = client.post(
        "/api/v1/waste-reports/",
        json=sample_report
    )

    assert response.status_code == 201

    photo_url = response.json()["photo_evidence_url"]

    with TestClient(api_app) as anonymous_client:

        response = anonymous_client.get(photo_url)

        assert response.status_code == 401

def test_concurrent_resolution_returns_one_success_one_conflict(client, sample_report):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    created = client.post("/api/v1/waste-reports/", json=sample_report)
    assert created.status_code == 201, created.text
    report_id = created.json()["id"]
    headers = {
        "Authorization": f"Bearer {create_access_token(1, 'ADMIN', 'admin@rimac.gob.pe')}"
    }
    ready = Barrier(2, timeout=10)

    def resolve(_):
        # Distinct clients and DB sessions; synchronize requests before PATCH.
        with TestClient(api_app, headers=headers) as worker:
            ready.wait()
            return worker.patch(f"/api/v1/waste-reports/{report_id}/resolve").status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(resolve, range(2))) == [200, 409]
