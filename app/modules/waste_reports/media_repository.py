from pathlib import Path
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.core.media import (
    PreparedImage,
    save_prepared_image,
)
from app.modules.waste_reports.models import WasteReportImage

class WasteReportMediaRepository:

    def __init__(self,
        db: Session,
        upload_dir: str | Path | None = None
    ):
        self.db = db
        self.upload_dir = Path(
            upload_dir or get_settings().MEDIA_UPLOAD_DIR
        )

    def find_by_hash(self,
        sha256_hash: str
        ) -> WasteReportImage | None:

        stmt = select(WasteReportImage).where(
            WasteReportImage.sha256_hash == sha256_hash
        )

        return self.db.scalar(stmt)

    def get_or_create(self,
        image: PreparedImage
        ) -> tuple[WasteReportImage, bool]:

        # 1. Buscar una fotografía idéntica
        existing = self.find_by_hash(image.sha256_hash)

        if existing is not None:

            if not (self.upload_dir / existing.file_path).is_file():
                raise FileNotFoundError(
                    "La imagen registrada no existe en el almacenamiento"
                )

            return existing, False

        # 2. Guardar la imagen
        filename = save_prepared_image(
            image,
            self.upload_dir
        )

        # 3. Preparar sus metadatos
        entity = WasteReportImage(
            file_path=filename,
            sha256_hash=image.sha256_hash,
            mime_type=image.mime_type,
            size_bytes=image.size_bytes,
            width=image.width,
            height=image.height
        )

        try:

            # 4. Registrar los metadatos
            with self.db.begin_nested():
                self.db.add(entity)
                self.db.flush()

        except IntegrityError:

            # Eliminar el archivo si falla el registro.
            (self.upload_dir / filename).unlink(missing_ok=True)

            existing = self.find_by_hash(image.sha256_hash)

            if existing is not None:
                return existing, False

            raise

        except Exception:

            # Eliminar el archivo si falla el registro.
            (self.upload_dir / filename).unlink(missing_ok=True)
            raise

        return entity, True