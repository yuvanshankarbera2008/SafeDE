"""Folder organizer for SafeDE PC.

Creates the standard SafeDE folder layout, classifies files (recognizing
WhatsApp media only when reliable relative-path metadata is provided), prevents
path traversal, never overwrites existing files, and generates unique names for
same-named files with different content.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .models import FileCategory
from .security import ensure_within_directory, sanitize_filename

IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif", ".bmp", ".dng"})
VIDEO_EXTS = frozenset({".mp4", ".mkv", ".mov", ".avi", ".webm", ".3gp", ".m4v"})
AUDIO_EXTS = frozenset({".mp3", ".m4a", ".wav", ".aac", ".ogg", ".opus", ".flac", ".amr"})
DOC_EXTS = frozenset(
    {
        ".pdf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".txt",
        ".csv",
        ".rtf",
        ".odt",
        ".ods",
        ".odp",
        ".md",
        ".json",
        ".xml",
    }
)

ALL_CATEGORY_DIRS = [
    FileCategory.WHATSAPP_IMAGES.value,
    FileCategory.WHATSAPP_VIDEOS.value,
    FileCategory.WHATSAPP_DOCUMENTS.value,
    FileCategory.WHATSAPP_AUDIO.value,
    FileCategory.PHOTOS.value,
    FileCategory.VIDEOS.value,
    FileCategory.DOCUMENTS.value,
    FileCategory.DOWNLOADS.value,
    FileCategory.AUDIO.value,
    FileCategory.OTHER.value,
]

STAGING_DIR_NAME = ".safede_staging"


def ensure_safede_structure(root_dir: Path) -> Path:
    """Create the SafeDE folder hierarchy inside root_dir."""
    root_dir = Path(root_dir).resolve()
    root_dir.mkdir(parents=True, exist_ok=True)
    for rel in ALL_CATEGORY_DIRS:
        (root_dir / rel).mkdir(parents=True, exist_ok=True)
    (root_dir / STAGING_DIR_NAME).mkdir(parents=True, exist_ok=True)
    return root_dir


def _is_reliable_whatsapp_path(source_relative_path: Optional[str]) -> bool:
    """Return True only when Android provided a genuine WhatsApp media path."""
    if not source_relative_path:
        return False
    norm = source_relative_path.replace("\\", "/").lower()
    markers = (
        "android/media/com.whatsapp/whatsapp/media/",
        "android/media/com.whatsapp.w4b/whatsapp business/media/",
        "whatsapp/media/whatsapp ",
        "whatsapp/media/",
    )
    return any(m in norm for m in markers)


def categorize_file(
    filename: str,
    mime_type: Optional[str] = None,
    category_hint: Optional[str] = None,
    source_relative_path: Optional[str] = None,
    organize_whatsapp: bool = True,
) -> FileCategory:
    """Classify a file into a SafeDE destination category."""
    ext = Path(filename).suffix.lower()
    mime = (mime_type or "").lower()
    hint = (category_hint or "").strip().lower()
    rel_norm = (source_relative_path or "").replace("\\", "/").lower()

    if organize_whatsapp and _is_reliable_whatsapp_path(source_relative_path):
        if "whatsapp images" in rel_norm or mime.startswith("image/") or ext in IMAGE_EXTS:
            return FileCategory.WHATSAPP_IMAGES
        if "whatsapp video" in rel_norm or mime.startswith("video/") or ext in VIDEO_EXTS:
            return FileCategory.WHATSAPP_VIDEOS
        if (
            "whatsapp audio" in rel_norm
            or "whatsapp voice notes" in rel_norm
            or mime.startswith("audio/")
            or ext in AUDIO_EXTS
        ):
            return FileCategory.WHATSAPP_AUDIO
        return FileCategory.WHATSAPP_DOCUMENTS

    if hint in ("downloads", "download") or rel_norm.startswith("download/"):
        return FileCategory.DOWNLOADS

    if mime.startswith("image/") or ext in IMAGE_EXTS or hint in ("photos", "photo", "images"):
        return FileCategory.PHOTOS
    if mime.startswith("video/") or ext in VIDEO_EXTS or hint in ("videos", "video"):
        return FileCategory.VIDEOS
    if mime.startswith("audio/") or ext in AUDIO_EXTS or hint == "audio":
        return FileCategory.AUDIO
    if ext in DOC_EXTS or hint in ("documents", "document"):
        return FileCategory.DOCUMENTS
    if "pdf" in mime or "document" in mime or "text/" in mime:
        return FileCategory.DOCUMENTS

    return FileCategory.OTHER


def build_unique_destination_path(
    root_dir: Path,
    category: FileCategory,
    raw_filename: str,
    strict: bool = True,
) -> Path:
    """Compute a safe, non-overwriting destination file path inside root_dir."""
    safe_name = sanitize_filename(raw_filename, strict=strict)
    category_dir = ensure_within_directory(root_dir, root_dir / category.value)
    category_dir.mkdir(parents=True, exist_ok=True)

    candidate = ensure_within_directory(root_dir, category_dir / safe_name)
    if not candidate.exists():
        return candidate

    stem = Path(safe_name).stem
    suffix = Path(safe_name).suffix
    counter = 1
    while counter < 10_000:
        alt_name = f"{stem} ({counter}){suffix}"
        candidate = ensure_within_directory(root_dir, category_dir / alt_name)
        if not candidate.exists():
            return candidate
        counter += 1

    raise RuntimeError(f"Could not generate unique filename for {safe_name}")


def get_staging_path(root_dir: Path, transfer_id: str) -> Path:
    """Return the safe temporary staging file path for an in-progress transfer."""
    safe_id = sanitize_filename(f"{transfer_id}.part", strict=True)
    staging_dir = root_dir / STAGING_DIR_NAME
    staging_dir.mkdir(parents=True, exist_ok=True)
    return ensure_within_directory(root_dir, staging_dir / safe_id)
