import base64
from io import BytesIO
import pytest
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.core.media import prepare_image
from app.modules.waste_reports.models import WasteReportImage
from app.modules.waste_reports.media_repository import (
    WasteReportMediaRepository
)

@pytest.fixture
def db():
    # Base de datos temporal para pruebas
    engine = create_engine("sqlite:///:memory:")

    WasteReportImage.__table__.create(bind=engine)

    with Session(engine) as session:
        yield session

    engine.dispose()

def generate_image(color="green"):

    buffer = BytesIO()

    Image.new(
        "RGB",
        (1600, 1200),
        color
    ).save(buffer, format="PNG")

    encoded = base64.b64encode(
        buffer.getvalue()
    ).decode("ascii")

    return prepare_image(
        f"data:image/png;base64,{encoded}"
    )

# TEST 1: Guardar metadatos correctamente
def test_save_image_metadata(db, tmp_path):

    repo = WasteReportMediaRepository(db, tmp_path)
    prepared = generate_image()
    result, created = repo.get_or_create(prepared)

    db.commit()

    assert created is True
    assert result.id > 0
    assert result.mime_type == "image/webp"
    assert result.sha256_hash == prepared.sha256_hash
    assert result.size_bytes == prepared.size_bytes
    assert result.width == prepared.width
    assert result.height == prepared.height
    assert (tmp_path / result.file_path).exists()

# TEST 2: Evitar imágenes duplicadas
def test_duplicate_image_is_reused(db, tmp_path):

    repo = WasteReportMediaRepository(db, tmp_path)
    prepared = generate_image()
    first, first_created = repo.get_or_create(prepared)
    db.commit()

    second, second_created = repo.get_or_create(prepared)
    db.commit()

    assert first_created is True
    assert second_created is False
    assert first.id == second.id
    assert first.file_path == second.file_path

    records = db.scalars(
        select(WasteReportImage)
    ).all()

    assert len(records) == 1
    assert len(list(tmp_path.glob("*.webp"))) == 1

# TEST 3: Almacenar imágenes diferentes
def test_different_images_are_stored(db, tmp_path):

    repo = WasteReportMediaRepository(db, tmp_path)
    first, first_created = repo.get_or_create(
        generate_image("green")
    )
    db.commit()

    second, second_created = repo.get_or_create(
        generate_image("blue")
    )
    db.commit()

    assert first_created is True
    assert second_created is True
    assert first.id != second.id
    assert first.sha256_hash != second.sha256_hash
    assert first.file_path != second.file_path
    assert len(list(tmp_path.glob("*.webp"))) == 2