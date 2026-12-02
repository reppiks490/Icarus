"""Boundary tests for the CSV batch extractor.

The extractor ingests vendor archives; a corrupt archive must not abort every
later batch, a zip bomb must not fill the disk, and an entry must not escape the
history tree no matter what path it declares.
"""
from __future__ import annotations

import io
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from icarus_engine import unzip_batches as uz


@pytest.fixture
def plant(tmp_path, monkeypatch):
    root = tmp_path / "unzipped"
    monkeypatch.setattr(uz, "ensure", lambda _plant=None: {"history/unzipped": str(root)})
    return root


def _zip(path: Path, entries: dict[str, str]) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        for name, body in entries.items():
            archive.writestr(name, body)


def test_entries_are_classified_contained_and_conflicts_reported(tmp_path, plant, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    monkeypatch.setattr(uz, "BATCHES", ["one.zip", "two.zip"])
    _zip(source / "one.zip", {
        "CME_NQ.csv": "execution-data",
        "../../escape.csv": "candidate-a",
        "random.csv": "candidate-one",
    })
    _zip(source / "two.zip", {"random.csv": "candidate-two-longer"})

    report = uz.unzip_batches(source)
    assert [row["ok"] for row in report["batches"]] == [True, True]
    assert (plant / "execution" / "CME_NQ.csv").read_text(encoding="utf-8") == "execution-data"
    assert (plant / "candidates" / "escape.csv").is_file()
    assert not (tmp_path / "escape.csv").exists()
    assert report["batches"][1]["conflicts"] == ["random.csv"]
    assert report["batches"][1]["skipped_existing"] == 1


def test_a_corrupt_archive_does_not_abort_later_batches(tmp_path, plant, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    monkeypatch.setattr(uz, "BATCHES", ["bad.zip", "good.zip"])
    (source / "bad.zip").write_bytes(b"this is not a zip")
    _zip(source / "good.zip", {"CME_ES.csv": "good"})

    report = uz.unzip_batches(source)
    assert report["batches"][0]["ok"] is False
    assert "BadZipFile" in report["batches"][0]["error"]
    assert report["batches"][1]["ok"] is True
    assert (plant / "execution" / "CME_ES.csv").is_file()


def test_an_entry_over_the_extraction_budget_is_never_written(tmp_path, plant, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    monkeypatch.setattr(uz, "BATCHES", ["big.zip"])
    monkeypatch.setattr(uz, "MAX_ENTRY_BYTES", 8)
    _zip(source / "big.zip", {"CME_NQ.csv": "x" * 64})

    report = uz.unzip_batches(source)
    assert report["batches"][0]["ok"] is False
    assert "budget" in report["batches"][0]["error"]
    assert not (plant / "execution" / "CME_NQ.csv").exists()


def test_a_corrupt_entry_does_not_leave_a_conflicting_partial_file(tmp_path, plant, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    monkeypatch.setattr(uz, "BATCHES", ["bad-entry.zip"])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("CME_NQ.csv", "header\n" + "x" * 2000)
    damaged = bytearray(buffer.getvalue())
    central = damaged.rfind(b"PK\x01\x02")
    damaged[central + 16] ^= 0xFF  # corrupt the central-directory CRC
    (source / "bad-entry.zip").write_bytes(damaged)

    report = uz.unzip_batches(source)
    assert report["batches"][0]["ok"] is False
    assert "BadZipFile" in report["batches"][0]["error"]
    assert not (plant / "execution" / "CME_NQ.csv").exists()


def test_the_total_extraction_budget_stops_later_entries(tmp_path, plant, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    monkeypatch.setattr(uz, "BATCHES", ["two.zip"])
    monkeypatch.setattr(uz, "MAX_ENTRY_BYTES", 1024)
    monkeypatch.setattr(uz, "MAX_TOTAL_BYTES", 8)
    _zip(source / "two.zip", {"CME_NQ.csv": "123456", "CME_ES.csv": "123456"})

    report = uz.unzip_batches(source)
    assert report["batches"][0]["ok"] is False
    assert "budget" in report["batches"][0]["error"]
    assert (plant / "execution" / "CME_NQ.csv").is_file()
    assert not (plant / "execution" / "CME_ES.csv").exists()


@pytest.mark.parametrize("max_entry,remaining_total", [(8, 100), (100, 8)])
def test_streamed_size_is_checked_even_when_declared_size_is_small(tmp_path, max_entry, remaining_total):
    class Reader:
        def __init__(self):
            self.chunks = [b"12345", b"67890"]

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, _size):
            return self.chunks.pop(0) if self.chunks else b""

    class FakeZip:
        def open(self, _info):
            return Reader()

    target = tmp_path / "CME_NQ.csv"
    with pytest.raises(ValueError, match="budget"):
        uz._extract_entry(FakeZip(), SimpleNamespace(filename="CME_NQ.csv"), target,
                          max_entry=max_entry, remaining_total=remaining_total)
    assert not target.exists()


def test_an_unsupported_compression_method_does_not_abort_later_batches(tmp_path, plant, monkeypatch):
    source = tmp_path / "src"
    source.mkdir()
    monkeypatch.setattr(uz, "BATCHES", ["unsupported.zip", "good.zip"])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("CME_NQ.csv", "x" * 64)
    damaged = bytearray(buffer.getvalue())
    for signature, offset in ((b"PK\x03\x04", 8), (b"PK\x01\x02", 10)):
        at = damaged.find(signature)
        damaged[at + offset:at + offset + 2] = (99).to_bytes(2, "little")
    (source / "unsupported.zip").write_bytes(damaged)
    _zip(source / "good.zip", {"CME_ES.csv": "good"})

    report = uz.unzip_batches(source)
    assert report["batches"][0]["ok"] is False
    assert "NotImplementedError" in report["batches"][0]["error"]
    assert report["batches"][1]["ok"] is True
    assert (plant / "execution" / "CME_ES.csv").is_file()
    assert not (plant / "execution" / "CME_NQ.csv").exists()
