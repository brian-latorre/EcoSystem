import argparse
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.database import engine
from app.core.media import (
    prepare_image,
    InvalidImageError
)
from app.modules.waste_reports.models import (
    AbandonedWasteReport,
    WasteReportImage
)
from app.modules.waste_reports.media_repository import (
    WasteReportMediaRepository
)

def migrate_images(apply=False):

    if engine.dialect.name != "postgresql":
        raise RuntimeError(
            "Esta migración está destinada a PostgreSQL"
        )

    settings = get_settings()

    print("Base de datos:", engine.url.database)
    print("Directorio:", settings.MEDIA_UPLOAD_DIR)
    print(
        "Modo:",
        "MIGRACIÓN" if apply else "SIMULACIÓN"
    )

    # Crear la tabla nueva solamente al aplicar la migración
    if apply:
        WasteReportImage.__table__.create(
            bind=engine,
            checkfirst=True
        )

    # Identificar denuncias con fotografías Base64
    with Session(engine) as db:

        report_ids = db.scalars(
            select(AbandonedWasteReport.id).where(
                AbandonedWasteReport.photo_evidence_url.like(
                    "data:image/%"
                )
            )
        ).all()

    print("Denuncias encontradas:", len(report_ids))

    migrated = 0
    skipped = 0

    for report_id in report_ids:

        with Session(engine) as db:

            stmt = select(
                AbandonedWasteReport.photo_evidence_url
            ).where(
                AbandonedWasteReport.id == report_id
            )

            if apply:
                stmt = stmt.with_for_update()

            original_photo = db.scalar(stmt)

            if not original_photo or not original_photo.startswith(
                "data:image/"
            ):
                skipped += 1
                continue

            try:
                prepared = prepare_image(original_photo)

            except InvalidImageError as exc:

                print(
                    f"Denuncia #{report_id}: omitida ({exc})"
                )

                skipped += 1
                continue

            # En simulación no se escriben archivos ni registros
            if not apply:

                print(
                    f"Denuncia #{report_id}: "
                    f"{len(original_photo)} bytes Base64 -> "
                    f"{prepared.size_bytes} bytes WebP"
                )

                continue

            media_repo = WasteReportMediaRepository(db)

            filename = None
            created = False

            try:

                # Guardar o reutilizar imagen
                image, created = media_repo.get_or_create(
                    prepared
                )

                filename = image.file_path

                # Generar nueva ruta
                image_url = (
                    f"{settings.API_V1_STR}"
                    f"/waste-reports/images/{filename}"
                )

                # Actualizar únicamente la referencia fotográfica
                db.execute(
                    update(AbandonedWasteReport)
                    .where(
                        AbandonedWasteReport.id == report_id
                    )
                    .values(
                        photo_evidence_url=image_url
                    )
                )

                db.flush()

            except Exception:

                db.rollback()

                if created and filename:
                    path = media_repo.upload_dir / filename
                    path.unlink(missing_ok=True)

                raise

            # Confirmar los cambios
            db.commit()

            migrated += 1

            print(
                f"Denuncia #{report_id}: migrada correctamente"
            )

    print("\n--- Resultado ---")
    print("Encontradas:", len(report_ids))
    print("Migradas:", migrated)
    print("Omitidas:", skipped)

if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Migrar fotografías Base64 a WebP"
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Aplicar la migración realmente"
    )

    args = parser.parse_args()

    migrate_images(apply=args.apply)