import base64
import binascii
import hashlib
from dataclasses import dataclass
from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError
from pathlib import Path
from uuid import uuid4
from app.core.config import get_settings

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 25_000_000
MAX_IMAGE_WIDTH = 1280
WEBP_QUALITY = 80

ALLOWED_FORMATS = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}

class InvalidImageError(Exception):
    """Error producido por una imagen inválida."""
    pass


@dataclass(frozen=True)
class PreparedImage:
    """Imagen optimizada y sus metadatos."""

    content: bytes
    sha256_hash: str
    mime_type: str
    size_bytes: int
    width: int
    height: int

def prepare_image(data_url: str) -> PreparedImage:
    """
    Imagen Base64 y transformar a formato WebP optimizado.
    """

    # 1. Validar la estructura del Data URL
    header, separator, encoded_data = data_url.partition(",")

    allowed_headers = {
        f"data:{mime};base64"
        for mime in ALLOWED_FORMATS.values()
    }

    if not separator or header not in allowed_headers:
        raise InvalidImageError(
            "Formato de imagen no permitido"
        )

    declared_mime = header.removeprefix("data:").split(";")[0]

    # 2. Limitar el tamaño
    max_encoded_length = 4 * ((MAX_IMAGE_BYTES + 2) // 3)

    if len(encoded_data) > max_encoded_length:
        raise InvalidImageError(
            "La imagen supera los 5 MB permitidos"
        )

    try:
        original_bytes = base64.b64decode(
            encoded_data,
            validate=True
        )

    except (ValueError, binascii.Error) as exc:
        raise InvalidImageError(
            "Contenido Base64 inválido"
        ) from exc

    if not original_bytes:
        raise InvalidImageError("La imagen está vacía")

    if len(original_bytes) > MAX_IMAGE_BYTES:
        raise InvalidImageError(
            "La imagen supera los 5 MB permitidos"
        )

    # 3. Calcular la huella digital SHA-256
    sha256_hash = hashlib.sha256(
        original_bytes
    ).hexdigest()

    try:

        # 4. Verificar que sea una imagen real
        with Image.open(
            BytesIO(original_bytes),
            formats=list(ALLOWED_FORMATS)
        ) as image:

            real_mime = ALLOWED_FORMATS.get(image.format)

            if real_mime != declared_mime:
                raise InvalidImageError(
                    "El tipo MIME no coincide con la imagen"
                )

            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise InvalidImageError(
                    "La resolución de la imagen es demasiado grande"
                )

            if getattr(image, "is_animated", False):
                raise InvalidImageError(
                    "No se permiten imágenes animadas"
                )

            image.load()

            # 5. Corregir la orientación de fotografías
            image = ImageOps.exif_transpose(image)

            # 6. Preparar canales de color
            if "A" in image.getbands() or "transparency" in image.info:
                image = image.convert("RGBA")
            else:
                image = image.convert("RGB")

            # 7. Redimensionar sin deformar
            image.thumbnail(
                (MAX_IMAGE_WIDTH, MAX_IMAGE_WIDTH),
                Image.Resampling.LANCZOS
            )

            width, height = image.size

            # 8. Eliminar metadatos innecesarios de la foto
            image.info.clear()

            # 9. Convertir a WebP con calidad 80
            output = BytesIO()

            image.save(
                output,
                format="WEBP",
                quality=WEBP_QUALITY,
                method=4,
                exif=b""
            )

            optimized_bytes = output.getvalue()

    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        OSError
    ) as exc:

        raise InvalidImageError(
            "El archivo no contiene una imagen válida"
        ) from exc

    # 10. Retornar la imagen y metadatos
    return PreparedImage(
        content=optimized_bytes,
        sha256_hash=sha256_hash,
        mime_type="image/webp",
        size_bytes=len(optimized_bytes),
        width=width,
        height=height,
    )

def save_prepared_image(
    image: PreparedImage,
    upload_dir: str | Path | None = None
    ) -> str:
    """
    Guarda una imagen WebP en el sistema de archivos y devuelve su nombre relativo.
    """

    # 1. Obtener el directorio de almacenamiento
    directory = Path(
        upload_dir or get_settings().MEDIA_UPLOAD_DIR
    )

    # 2. Crear el directorio si no existe
    directory.mkdir(parents=True, exist_ok=True)

    # 3. Generar un nombre único mediante UUIDv4
    filename = f"{uuid4().hex}.webp"

    file_path = directory / filename

    # 4. Guardar los bytes de la imagen sin sobrescribir
    with file_path.open("xb") as file:
        try:
            file.write(image.content)
        except OSError:
            file.close()
            file_path.unlink(missing_ok=True)
            raise

    return filename