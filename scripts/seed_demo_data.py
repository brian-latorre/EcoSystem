import base64
from datetime import datetime, timezone
from pathlib import Path
import struct
import sys
from typing import Optional
import zlib

from sqlalchemy import select, text
from sqlalchemy.orm import Session

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.database import SessionLocal
from app.modules.auth.models import User
from app.modules.drop_and_go.models import DropAndGoRequest
from app.modules.plant.models import PlantProcessingRecord
from app.modules.rewards.models import WalletTransaction, WalletTransactionType


def _build_local_png_data_uri(r: int, g: int, b: int, width: int = 120, height: int = 80) -> str:
    """Genera un PNG local compacto en Data URI sin dependencias externas."""
    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw_row = b"\x00" + bytes([r, g, b]) * width
    raw_data = raw_row * height
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw_data, level=9))
        + _chunk(b"IEND", b"")
    )
    encoded = base64.b64encode(png_bytes).decode("ascii")
    return f"data:image/png;base64,{encoded}"


DEMO_WASTE_REPORTS = [
    {
        "description": "Acumulación de bolsas de residuos domésticos junto al poste de alumbrado.",
        "photo_evidence_url": _build_local_png_data_uri(226, 232, 240),
        "address_reference": "Av. Samuel Alcázar cdra. 4, Rímac",
        "latitude": -12.0278,
        "longitude": -77.0312,
    },
    {
        "description": "Residuos de cartón y envases plásticos abandonados en la esquina peatonal.",
        "photo_evidence_url": _build_local_png_data_uri(209, 250, 229),
        "address_reference": "Jr. Trujillo cdra. 5, Rímac",
        "latitude": -12.0394,
        "longitude": -77.0285,
    },
    {
        "description": "Restos de poda y desechos reciclables fuera de horario de recolección.",
        "photo_evidence_url": _build_local_png_data_uri(254, 243, 199),
        "address_reference": "Parque del Maestro, Av. Alcázar, Rímac",
        "latitude": -12.0268,
        "longitude": -77.0321,
    },
]

DEMO_PROCESSED_PACKAGES = [
    {
        "package_code": "ECO-DEMO-PL01",
        "container_code": "CONT-RIMAC-01",
        "material_type": "PLASTICO",
        "weight_range": "5-10kg",
        "zone_sector": "Rímac Centro",
        "verified_weight_kg": 6.4,
        "points_awarded": 32,
        "co2_saved_kg": 9.28,
        "observations": "Botellas PET limpias y compactadas.",
    },
    {
        "package_code": "ECO-DEMO-PA02",
        "container_code": "CONT-RIMAC-02",
        "material_type": "PAPEL",
        "weight_range": "5-10kg",
        "zone_sector": "Rímac Centro",
        "verified_weight_kg": 8.0,
        "points_awarded": 24,
        "co2_saved_kg": 7.20,
        "observations": "Cartón seco y papel de archivo.",
    },
    {
        "package_code": "ECO-DEMO-VI03",
        "container_code": "CONT-RIMAC-03",
        "material_type": "VIDRIO",
        "weight_range": "0-5kg",
        "zone_sector": "Av. Alcázar",
        "verified_weight_kg": 4.5,
        "points_awarded": 18,
        "co2_saved_kg": 3.15,
        "observations": "Envases de vidrio clasificados sin roturas.",
    },
    {
        "package_code": "ECO-DEMO-ME04",
        "container_code": "CONT-RIMAC-06",
        "material_type": "METAL",
        "weight_range": "0-5kg",
        "zone_sector": "Caquetá",
        "verified_weight_kg": 3.5,
        "points_awarded": 28,
        "co2_saved_kg": 14.00,
        "observations": "Latas de aluminio prensadas.",
    },
]

DEMO_QUEUE_PACKAGES = [
    {
        "package_code": "ECO-DEMO-Q001",
        "container_code": "CONT-RIMAC-01",
        "material_type": "PLASTICO",
        "weight_range_declared": "5-10kg",
        "zone_sector": "Rímac Centro",
    },
    {
        "package_code": "ECO-DEMO-Q002",
        "container_code": "CONT-RIMAC-02",
        "material_type": "PAPEL",
        "weight_range_declared": "0-5kg",
        "zone_sector": "Rímac Centro",
    },
]


def _seed_waste_reports(db: Session, citizen_id: int) -> int:
    is_postgres = db.bind is not None and db.bind.dialect.name == "postgresql"
    created = 0
    now = datetime.now(timezone.utc)

    for rep in DEMO_WASTE_REPORTS:
        existing = db.execute(
            text(
                "SELECT id, photo_evidence_url FROM abandoned_waste_reports "
                "WHERE address_reference = :addr AND description = :desc"
            ),
            {"addr": rep["address_reference"], "desc": rep["description"]},
        ).first()
        if existing:
            if str(existing[1] or "").startswith("https://placehold.co/"):
                db.execute(
                    text(
                        "UPDATE abandoned_waste_reports SET photo_evidence_url = :photo WHERE id = :id"
                    ),
                    {"photo": rep["photo_evidence_url"], "id": existing[0]},
                )
            continue

        if is_postgres:
            from geoalchemy2.elements import WKTElement
            from app.modules.waste_reports.models import AbandonedWasteReport

            db.add(
                AbandonedWasteReport(
                    citizen_id=citizen_id,
                    description=rep["description"],
                    photo_evidence_url=rep["photo_evidence_url"],
                    address_reference=rep["address_reference"],
                    latitude=rep["latitude"],
                    longitude=rep["longitude"],
                    geom=WKTElement(f"POINT({rep['longitude']} {rep['latitude']})", srid=4326),
                    status="PENDIENTE",
                )
            )
        else:
            db.execute(
                text(
                    """
                    INSERT INTO abandoned_waste_reports
                        (citizen_id, description, photo_evidence_url, address_reference, latitude, longitude, geom, status, created_at)
                    VALUES
                        (:citizen_id, :description, :photo, :address, :lat, :lon, :geom, 'PENDIENTE', :created_at)
                    """
                ),
                {
                    "citizen_id": citizen_id,
                    "description": rep["description"],
                    "photo": rep["photo_evidence_url"],
                    "address": rep["address_reference"],
                    "lat": rep["latitude"],
                    "lon": rep["longitude"],
                    "geom": f"POINT({rep['longitude']} {rep['latitude']})",
                    "created_at": now,
                },
            )
        created += 1
    return created


def _seed_processed_packages(db: Session, citizen_id: int, operator_id: int) -> int:
    created = 0
    for item in DEMO_PROCESSED_PACKAGES:
        pkg = db.scalar(
            select(DropAndGoRequest).where(
                DropAndGoRequest.package_code == item["package_code"]
            )
        )
        if not pkg:
            db.add(
                DropAndGoRequest(
                    package_code=item["package_code"],
                    citizen_id=citizen_id,
                    container_code=item["container_code"],
                    material_type=item["material_type"],
                    weight_range_declared=item["weight_range"],
                    zone_sector=item["zone_sector"],
                    status="PROCESADO_EN_PLANTA",
                )
            )

        rec = db.scalar(
            select(PlantProcessingRecord).where(
                PlantProcessingRecord.package_code == item["package_code"]
            )
        )
        if not rec:
            db.add(
                PlantProcessingRecord(
                    package_code=item["package_code"],
                    citizen_id=citizen_id,
                    operator_id=operator_id,
                    declared_material=item["material_type"],
                    verified_material=item["material_type"],
                    verified_weight_kg=item["verified_weight_kg"],
                    points_awarded=item["points_awarded"],
                    co2_saved_kg=item["co2_saved_kg"],
                    is_contaminated=False,
                    observations=item["observations"],
                )
            )
            created += 1
    return created


def _seed_queue_packages(db: Session, citizen_id: int) -> int:
    created = 0
    for item in DEMO_QUEUE_PACKAGES:
        existing = db.scalar(
            select(DropAndGoRequest).where(
                DropAndGoRequest.package_code == item["package_code"]
            )
        )
        if existing:
            continue
        db.add(
            DropAndGoRequest(
                package_code=item["package_code"],
                citizen_id=citizen_id,
                container_code=item["container_code"],
                material_type=item["material_type"],
                weight_range_declared=item["weight_range_declared"],
                zone_sector=item["zone_sector"],
                status="RECOLECTADA",
            )
        )
        created += 1
    return created


def _seed_wallet_credit(db: Session, citizen: User) -> int:
    existing = db.scalar(
        select(WalletTransaction).where(
            WalletTransaction.user_id == citizen.id,
            WalletTransaction.reference_code == "ECO-DEMO-INIT",
        )
    )
    if existing:
        return 0
    db.add(
        WalletTransaction(
            user_id=citizen.id,
            transaction_type=WalletTransactionType.CREDITO.value,
            points_delta=50,
            balance_after=citizen.eco_points_balance,
            reference_code="ECO-DEMO-INIT",
            description="Saldo inicial por entregas verificadas en planta",
        )
    )
    return 1


def run_demo_seed(db: Optional[Session] = None) -> dict:
    owns_session = db is None
    session = db or SessionLocal()
    try:
        citizen = session.scalar(select(User).where(User.email == "ciudadano@rimac.pe"))
        if not citizen:
            citizen = session.scalar(select(User).where(User.role == "CIUDADANO"))
        operator = session.scalar(select(User).where(User.email == "operario@rimac.pe"))

        citizen_id = citizen.id if citizen else 1
        operator_id = operator.id if operator else 1

        reports_created = _seed_waste_reports(session, citizen_id)
        processed_created = _seed_processed_packages(session, citizen_id, operator_id)
        queue_created = _seed_queue_packages(session, citizen_id)
        wallet_created = _seed_wallet_credit(session, citizen) if citizen else 0

        session.commit()
        return {
            "waste_reports_created": reports_created,
            "processed_packages_created": processed_created,
            "queue_packages_created": queue_created,
            "wallet_transactions_created": wallet_created,
        }
    except Exception:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()


if __name__ == "__main__":
    from app.modules.auth.seed import run_seed as seed_auth
    from app.modules.containers.seed import run_seed as seed_containers
    from app.modules.governance.seed import run_seed as seed_governance
    from app.modules.rewards.seed import run_seed as seed_rewards

    seed_auth()
    seed_containers()
    seed_governance()
    seed_rewards()
    summary = run_demo_seed()
    print(f"Datos semilla demo aplicados: {summary}")
