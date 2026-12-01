"""Upload file sanitization, magic-byte verification, and metadata completeness checks."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from pydantic import ValidationError

from services.api.app.schemas import (
    MediaKind,
    MediaMetadata,
    MediaMetadataInput,
    MetadataStatus,
)

_ALLOWED_EXTENSIONS: dict[str, tuple[MediaKind, str]] = {
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".png": ("image", "image/png"),
    ".tif": ("image", "image/tiff"),
    ".tiff": ("image", "image/tiff"),
    ".mp4": ("video", "video/mp4"),
    ".mov": ("video", "video/quicktime"),
}

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_CHUNK_SIZE = 1024 * 1024


@dataclass(frozen=True)
class ValidatedUpload:
    """Result of streaming and validating an uploaded media file."""

    original_filename: str
    extension: str
    media_kind: MediaKind
    content_type: str
    raw_bytes: bytes
    sha256: str


def sanitize_filename(raw_name: str | None) -> tuple[str, str]:
    """Strip directory traversal components and validate an allowed extension."""
    if not raw_name or "\x00" in raw_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing or invalid filename.",
        )

    base = Path(raw_name.replace("\\", "/")).name
    if not base or base in (".", "..") or ".." in raw_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename contains disallowed path components.",
        )

    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    ext = Path(base).suffix.lower()
    if ext not in _ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(_ALLOWED_EXTENSIONS))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{ext or 'none'}'. Allowed: {allowed}.",
        )

    safe_stem = cleaned[:80] if cleaned else f"upload{ext}"
    if not safe_stem.lower().endswith(ext):
        safe_stem = f"{safe_stem}{ext}"
    return safe_stem, ext


def _matches_magic_bytes(header: bytes, ext: str) -> bool:
    """Verify file header magic bytes match the claimed extension."""
    if ext in (".jpg", ".jpeg"):
        return header.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".tif", ".tiff"):
        return header.startswith((b"II*\x00", b"MM\x00*"))
    if ext in (".mp4", ".mov"):
        return len(header) >= 12 and header[4:8] == b"ftyp"
    return False


async def read_and_validate_upload(
    upload: UploadFile,
    max_bytes: int,
) -> ValidatedUpload:
    """Stream upload bytes within size bounds and validate magic bytes."""
    safe_name, ext = sanitize_filename(upload.filename)
    media_kind, canonical_mime = _ALLOWED_EXTENSIONS[ext]

    chunks: list[bytes] = []
    total_bytes = 0
    digest = hashlib.sha256()

    while True:
        chunk = await upload.read(_CHUNK_SIZE)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Uploaded file exceeds maximum allowed size of {max_bytes} bytes.",
            )
        digest.update(chunk)
        chunks.append(chunk)

    if total_bytes == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    raw_bytes = b"".join(chunks)
    if not _matches_magic_bytes(raw_bytes[:16], ext):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File content does not match expected {ext} media signature.",
        )

    return ValidatedUpload(
        original_filename=safe_name,
        extension=ext,
        media_kind=media_kind,
        content_type=canonical_mime,
        raw_bytes=raw_bytes,
        sha256=digest.hexdigest(),
    )


def parse_and_assess_metadata(metadata_json: str | None) -> MediaMetadata:
    """Parse optional metadata JSON and report missing telemetry/calibration fields honestly."""
    if metadata_json is None or not metadata_json.strip():
        parsed = MediaMetadataInput()
    else:
        try:
            raw_obj = json.loads(metadata_json)
            parsed = MediaMetadataInput.model_validate(raw_obj)
        except (json.JSONDecodeError, ValidationError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid metadata_json payload: {exc}",
            ) from exc

    missing_fields: list[str] = []
    if parsed.captured_at_utc is None:
        missing_fields.append("captured_at_utc")
    if parsed.gnss is None:
        missing_fields.append("gnss")
    else:
        if parsed.gnss.altitude_m is None:
            missing_fields.append("gnss.altitude_m")
        if parsed.gnss.horizontal_accuracy_m is None:
            missing_fields.append("gnss.horizontal_accuracy_m")

    if parsed.orientation is None or (
        parsed.orientation.yaw_deg is None
        and parsed.orientation.pitch_deg is None
        and parsed.orientation.roll_deg is None
    ):
        missing_fields.append("orientation")

    if parsed.intrinsics is None or parsed.intrinsics.focal_length_px is None:
        missing_fields.append("intrinsics.focal_length_px")

    if not missing_fields:
        meta_status: MetadataStatus = "complete"
    elif parsed.gnss is None and parsed.captured_at_utc is None and parsed.orientation is None:
        meta_status = "missing"
    else:
        meta_status = "partial"

    return MediaMetadata(
        source_type=parsed.source_type,
        captured_at_utc=parsed.captured_at_utc,
        gnss=parsed.gnss,
        orientation=parsed.orientation,
        intrinsics=parsed.intrinsics,
        missing_fields=missing_fields,
        metadata_status=meta_status,
    )
