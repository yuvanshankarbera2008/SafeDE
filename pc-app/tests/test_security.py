"""Tests for filename sanitization, traversal protection, TLS cert generation, and rate limiting."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.security import (
    SlidingWindowRateLimiter,
    UnsafeFilenameError,
    ensure_tls_certificate,
    ensure_within_directory,
    normalize_sha256,
    sanitize_filename,
)


class TestFilenameSanitization:
    def test_accepts_normal_filename(self):
        assert sanitize_filename("IMG_20261224_120000.jpg") == "IMG_20261224_120000.jpg"

    def test_accepts_unicode_filename(self):
        assert sanitize_filename("vacation_photo_é.png") == "vacation_photo_é.png"

    @pytest.mark.parametrize(
        "bad_name",
        [
            "",
            ".",
            "..",
            "../secret.txt",
            "..\\Windows\\System32\\cmd.exe",
            "folder/file.jpg",
            "folder\\file.jpg",
            "C:evil.exe",
            "hello\x00.jpg",
            "bad<name>.pdf",
            "bad:name.pdf",
            "bad*name?.pdf",
        ],
    )
    def test_rejects_unsafe_filenames_and_traversal(self, bad_name: str):
        with pytest.raises(UnsafeFilenameError):
            sanitize_filename(bad_name, strict=True)

    def test_prefixes_windows_reserved_names(self):
        assert sanitize_filename("CON.txt") == "_CON.txt"
        assert sanitize_filename("nul.pdf") == "_nul.pdf"

    def test_ensure_within_directory_blocks_escape(self, tmp_path: Path):
        base = tmp_path / "SafeDE"
        base.mkdir()
        outside = tmp_path / "outside.txt"
        with pytest.raises(UnsafeFilenameError):
            ensure_within_directory(base, outside)

    def test_ensure_within_directory_allows_child(self, tmp_path: Path):
        base = tmp_path / "SafeDE"
        child = base / "Photos" / "a.jpg"
        resolved = ensure_within_directory(base, child)
        assert resolved == child.resolve()


class TestSha256AndCerts:
    def test_normalize_sha256(self):
        valid = "A" * 64
        assert normalize_sha256(valid) == "a" * 64
        with pytest.raises(ValueError):
            normalize_sha256("not-a-hash")

    def test_tls_certificate_generation_and_reuse(self, tmp_path: Path):
        cert_path, key_path, fp1 = ensure_tls_certificate(tmp_path / "certs", extra_ips=["127.0.0.1"])
        assert cert_path.is_file()
        assert key_path.is_file()
        assert len(fp1) == 64

        _, _, fp2 = ensure_tls_certificate(tmp_path / "certs", extra_ips=["127.0.0.1"])
        assert fp1 == fp2

    def test_rate_limiter_blocks_after_limit(self):
        rl = SlidingWindowRateLimiter(max_requests=3, window_seconds=60.0)
        assert rl.allow("10.0.0.1") is True
        assert rl.allow("10.0.0.1") is True
        assert rl.allow("10.0.0.1") is True
        assert rl.allow("10.0.0.1") is False
        assert rl.allow("10.0.0.2") is True
