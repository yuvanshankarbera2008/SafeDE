"""Tests for SafeDE folder organizer, WhatsApp detection, and unique naming."""

from __future__ import annotations

from pathlib import Path

from backend.models import FileCategory
from backend.organizer import (
    ALL_CATEGORY_DIRS,
    build_unique_destination_path,
    categorize_file,
    ensure_safede_structure,
)


def test_creates_complete_folder_structure(tmp_path: Path):
    root = ensure_safede_structure(tmp_path / "SafeDE")
    for rel in ALL_CATEGORY_DIRS:
        assert (root / rel).is_dir()
    assert (root / ".safede_staging").is_dir()


def test_whatsapp_categorization_only_when_path_is_reliable():
    # Genuine WhatsApp path
    assert (
        categorize_file(
            "IMG-20261224-WA0001.jpg",
            source_relative_path="Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Images/IMG-20261224-WA0001.jpg",
        )
        == FileCategory.WHATSAPP_IMAGES
    )
    assert (
        categorize_file(
            "VID-001.mp4",
            source_relative_path="Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Video/VID-001.mp4",
        )
        == FileCategory.WHATSAPP_VIDEOS
    )
    assert (
        categorize_file(
            "invoice.pdf",
            source_relative_path="Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Documents/invoice.pdf",
        )
        == FileCategory.WHATSAPP_DOCUMENTS
    )
    assert (
        categorize_file(
            "PTT-001.opus",
            source_relative_path="Android/media/com.whatsapp/WhatsApp/Media/WhatsApp Voice Notes/2026/PTT-001.opus",
        )
        == FileCategory.WHATSAPP_AUDIO
    )
    # Without reliable source path, classify as regular Photos instead of guessing WhatsApp
    assert categorize_file("IMG-20261224-WA0001.jpg") == FileCategory.PHOTOS


def test_unique_filename_never_overwrites_existing(tmp_path: Path):
    root = ensure_safede_structure(tmp_path / "SafeDE")
    p1 = build_unique_destination_path(root, FileCategory.PHOTOS, "photo.jpg")
    p1.write_bytes(b"first")
    p2 = build_unique_destination_path(root, FileCategory.PHOTOS, "photo.jpg")
    assert p2 != p1
    assert p2.name == "photo (1).jpg"
    assert p1.read_bytes() == b"first"
