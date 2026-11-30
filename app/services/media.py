import asyncio
import io
import warnings
from typing import TYPE_CHECKING

from PIL import Image, ImageOps

from config import settings

if TYPE_CHECKING:
    from bot.transport.client import MaxClient


class MediaValidationError(RuntimeError):
    """Image failed validation or normalization."""


def validate_image_urls(urls: list[str]) -> None:
    if len(urls) > settings.MAX_ATTACHMENTS:
        raise MediaValidationError("Too many images")
    if any(not isinstance(url, str) or len(url) > settings.MAX_MEDIA_URL_LENGTH for url in urls):
        raise MediaValidationError("Invalid image URL")


def _prepare_image(image_bytes: bytes, index: int) -> tuple[bytes, str]:
    if not image_bytes or len(image_bytes) > settings.MEDIA_MAX_BYTES:
        raise MediaValidationError("Image is empty or too large")
    Image.MAX_IMAGE_PIXELS = settings.MEDIA_MAX_PIXELS
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(image_bytes)) as image:
                image_format = (image.format or "").upper()
                if image_format not in {"JPEG", "JPG", "PNG", "GIF", "BMP", "TIFF"}:
                    raise MediaValidationError("Unsupported image format")
                if image.width * image.height > settings.MEDIA_MAX_PIXELS:
                    raise MediaValidationError("Image resolution is too large")
                if getattr(image, "n_frames", 1) > 1:
                    raise MediaValidationError("Animated images are not supported")
                image.verify()
            with Image.open(io.BytesIO(image_bytes)) as image:
                normalized = ImageOps.exif_transpose(image).convert("RGB")
                output = io.BytesIO()
                normalized.save(output, format="JPEG", quality=85, optimize=True)
                result = output.getvalue()
    except MediaValidationError:
        raise
    except Exception as exc:
        raise MediaValidationError("Image validation failed") from exc
    if len(result) > settings.MEDIA_MAX_BYTES:
        raise MediaValidationError("Normalized image is too large")
    return result, f"channel_{index}.jpg"


async def prepare_image(image_bytes: bytes, index: int) -> tuple[bytes, str]:
    return await asyncio.to_thread(_prepare_image, image_bytes, index)


async def upload_images(image_urls: list[str], max_client: "MaxClient") -> list[dict]:
    validate_image_urls(image_urls)
    attachments: list[dict] = []
    total_bytes = 0
    for index, url in enumerate(image_urls, start=1):
        image_bytes = await max_client.download_file(url)
        total_bytes += len(image_bytes)
        if total_bytes > settings.MEDIA_MAX_TOTAL_BYTES:
            raise MediaValidationError("Total image size is too large")
        normalized, filename = await prepare_image(image_bytes, index)
        payload = await max_client.upload_image(normalized, filename)
        attachments.append({"type": "image", "payload": payload})
    return attachments
