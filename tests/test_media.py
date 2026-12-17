import base64
import hashlib
from uuid import UUID
from app.core.media import save_prepared_image
from io import BytesIO
import pytest
from PIL import Image
from app.core.media import (
    prepare_image,
    InvalidImageError,
    MAX_IMAGE_BYTES,
)

# Generar imágenes para las pruebas
def create_test_image(
    width=2400,
    height=1600,
    image_format="PNG"
):
    buffer = BytesIO()

    Image.new(
        "RGB",
        (width, height),
        "green"
    ).save(buffer, format=image_format)

    return buffer.getvalue()

# Convertir bytes a Data URL
def build_data_url(content, mime="image/png"):
    encoded = base64.b64encode(content).decode("ascii")
    return f"data:{mime};base64,{encoded}"

# TEST 1: Conversión a WebP
@pytest.mark.parametrize(
    "image_format,mime",
    [
        ("JPEG", "image/jpeg"),
        ("PNG", "image/png"),
        ("WEBP", "image/webp"),
    ]
)
def test_convert_image_to_webp(image_format, mime):
    original = create_test_image(
        image_format=image_format
    )
    result = prepare_image(
        build_data_url(original, mime)
    )

    assert result.mime_type == "image/webp"
    assert result.size_bytes > 0

    with Image.open(BytesIO(result.content)) as image:
        assert image.format == "WEBP"

# TEST 2: Redimensionamiento
def test_resize_image():
    original = create_test_image(2400, 1600)
    result = prepare_image(build_data_url(original))

    assert result.width == 1280
    assert result.height == 853

# TEST 3: No ampliar imágenes pequeñas
def test_small_image_keeps_dimensions():
    original = create_test_image(640, 480)
    result = prepare_image(build_data_url(original))

    assert result.width == 640
    assert result.height == 480

# TEST 4: Generación correcta del hash SHA-256
def test_generate_sha256():
    original = create_test_image()
    result = prepare_image(build_data_url(original))
    expected_hash = hashlib.sha256(original).hexdigest()

    assert result.sha256_hash == expected_hash
    assert len(result.sha256_hash) == 64

# TEST 5: Imágenes iguales generan el mismo hash
def test_identical_images_have_same_hash():
    original = create_test_image()
    payload = build_data_url(original)
    first = prepare_image(payload)
    second = prepare_image(payload)

    assert first.sha256_hash == second.sha256_hash

# TEST 6: Rechazar Base64 inválido
def test_reject_invalid_base64():
    with pytest.raises(InvalidImageError):
        prepare_image("data:image/png;base64,!!invalid!!")

# TEST 7: Rechazar archivos que no sean imágenes
def test_reject_fake_image():
    payload = build_data_url(b"Esto no es una imagen")

    with pytest.raises(InvalidImageError):
        prepare_image(payload)

# TEST 8: Rechazar MIME incorrecto
def test_reject_mime_mismatch():
    original = create_test_image(image_format="PNG")
    payload = build_data_url(
        original,
        mime="image/jpeg"
    )

    with pytest.raises(InvalidImageError):
        prepare_image(payload)

# TEST 9: Rechazar archivos superiores a 5 MB
def test_reject_oversized_image():
    oversized = b"x" * (MAX_IMAGE_BYTES + 1)
    payload = build_data_url(oversized)

    with pytest.raises(InvalidImageError):
        prepare_image(payload)

# TEST 10: Verificar metadatos de la imagen
def test_image_metadata():
    original = create_test_image()
    result = prepare_image(build_data_url(original))

    assert result.size_bytes == len(result.content)

    with Image.open(BytesIO(result.content)) as image:
        assert result.width == image.width
        assert result.height == image.height

# TEST 11: Guardar una imagen físicamente
def test_save_image_to_storage(tmp_path):
    original = create_test_image()
    prepared = prepare_image(build_data_url(original))
    filename = save_prepared_image(prepared, tmp_path)
    saved_file = tmp_path / filename

    assert saved_file.exists()
    assert saved_file.suffix == ".webp"
    assert saved_file.read_bytes() == prepared.content

# TEST 12: Comprobar el uso de UUIDv4
def test_saved_image_uses_uuid4(tmp_path):
    original = create_test_image()
    prepared = prepare_image(build_data_url(original))
    filename = save_prepared_image(prepared, tmp_path)
    identifier = UUID(filename.removesuffix(".webp"))

    assert identifier.version == 4

# TEST 13: No sobrescribir archivos existentes
def test_saved_images_have_unique_names(tmp_path):
    original = create_test_image()
    prepared = prepare_image(build_data_url(original))
    first = save_prepared_image(prepared, tmp_path)
    second = save_prepared_image(prepared, tmp_path)

    assert first != second
    assert (tmp_path / first).exists()
    assert (tmp_path / second).exists()