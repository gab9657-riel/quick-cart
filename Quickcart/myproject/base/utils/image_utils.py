import os
from io import BytesIO
from PIL import Image, UnidentifiedImageError
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import InMemoryUploadedFile

ALLOWED_IMAGE_EXTENSIONS = [".jpg", ".jpeg", ".png", ".gif", ".webp"]
ALLOWED_IMAGE_FORMATS = ["JPEG", "PNG", "GIF", "WEBP"]
MAX_IMAGE_SIZE = 5 * 1024 * 1024
MAX_DIMENSION = 1080
WEBP_QUALITY = 80
JPEG_QUALITY = 85


def secure_validate_and_optimize_image(upload):
    if not upload:
        return upload

    # extension check
    name, ext = os.path.splitext(upload.name)
    ext = ext.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError(
            f"Unsupported file extension: {ext}. Allowed:{', '.join(ALLOWED_IMAGE_EXTENSIONS)}"
        )

    # size check
    if upload.size > MAX_IMAGE_SIZE:
        raise ValidationError("Image file too large (max 5MB).")

    # verify header
    try:
        img = Image.open(upload)
        img.verify()
    except (UnidentifiedImageError, Exception):
        raise ValidationError("Uploaded file is not a valid image or is corrupted.")

    # process
    upload.seek(0)
    try:
        img = Image.open(upload)
    except Exception:
        raise ValidationError("Unable to process uploaded image safely.")

    # format check
    detected = (img.format or "").upper()
    if detected not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError(f"Unsupported image format: {detected}.")
    # dimension check
    w, h = img.size
    if w > (MAX_DIMENSION * 5) or h > (MAX_DIMENSION * 5):
        raise ValidationError(
            "Image dimensions are suspiciously large and were rejected."
        )

    # resize

    if w > MAX_DIMENSION or h > MAX_DIMENSION:
        img = img.copy()
        img.thumbnail((MAX_DIMENSION, MAX_DIMENSION))

    # Decide output
    img_io = BytesIO()
    original_format = detected
    # handle gifs
    if original_format == "GIF":
        try:
            upload.seek(0)
            data = upload.read()
            img_io.write(data)
            new_ext = ".gif"
            content_type = "image/gif"
            img_io.seek(0)
        except Exception:
            raise ValidationError("Failed to preserve GIF upload.")
    else:
        try:
            img.load()
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGBA")
            else:
                img = img.convert("RGB")
            try:
                img.save(
                    img_io, format="WEBP", quality=WEBP_QUALITY, optimize=True, method=6
                )
                new_ext = ".webp"
                content_type = "image/webp"
            except OSError:
                img_io = BytesIO()
                img.save(img_io, format="WEBP", quality=WEBP_QUALITY)
                new_ext = ".webp"
                content_type = "image/webp"
        except Exception:
            img_io = BytesIO()
            img.convert("RGB").save(
                img_io, format="JPEG", quality=JPEG_QUALITY, optimize=True
            )
            new_ext = ".jpg"
            content_type = "image/jpeg"
        img_io.seek(0)

    # wrap into inMemoryUF for django to accept
    processed_size = img_io.tell()
    img_io.seek(0)
    new_name = f"{name}{new_ext}"
    processed_file = InMemoryUploadedFile(
        file=img_io,
        field_name="image",
        name=new_name,
        content_type=content_type,
        size=processed_size,
        charset=None,
    )
    return processed_file
