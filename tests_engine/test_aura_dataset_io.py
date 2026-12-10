from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path

import pytest

from icarus_engine.ascendancy.aura_dataset_io import RegisteredDatasetReader


def registration(path, raw):
    return {"relative_path": path, "sha256": hashlib.sha256(raw).hexdigest(),
            "partition": "development", "data_kind": "synthetic_fixture", "evaluation_as_of": 1}


def test_registered_reader_reads_exact_utf8_without_worker_state(tmp_path):
    raw = b'{ "value": 1 }\n'
    (tmp_path / "data.json").write_bytes(raw)
    loaded = RegisteredDatasetReader(tmp_path).read(registration("data.json", raw))
    assert loaded.dataset_json.encode() == raw
    assert loaded.provenance_json is None
    assert not (tmp_path / "research").exists()
    with pytest.raises(FrozenInstanceError):
        loaded.dataset_json = "changed"


@pytest.mark.parametrize("path", ["../x", "/x", "x//y", "x/./y", "x\\y", "C:x", "x\x00y"])
def test_common_byte_reader_rejects_path_escape(tmp_path, path):
    with pytest.raises(ValueError):
        RegisteredDatasetReader(tmp_path).read_bytes(path, expected_sha256="a" * 64, max_bytes=8)


def test_reader_applies_hard_limits_hash_and_utf8(tmp_path):
    raw = b"\xff"
    (tmp_path / "bad").write_bytes(raw)
    reader = RegisteredDatasetReader(tmp_path)
    assert reader.read_bytes("bad", expected_sha256=hashlib.sha256(raw).hexdigest(), max_bytes=1) == raw
    with pytest.raises(UnicodeError):
        reader.read(registration("bad", raw))
    with pytest.raises(ValueError, match="registration"):
        reader.read_bytes("bad", expected_sha256="0" * 64, max_bytes=1)
    for limit in (0, True, 16_777_217):
        with pytest.raises(ValueError, match="bound"):
            reader.read_bytes("bad", expected_sha256="a" * 64, max_bytes=limit)
    with pytest.raises(ValueError, match="bound"):
        RegisteredDatasetReader(tmp_path, max_provenance_bytes=65_537)


def test_reader_refuses_root_replacement_and_symlink(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    raw = b"{}"
    (root / "data").write_bytes(raw)
    reader = RegisteredDatasetReader(root)
    root.rename(tmp_path / "old")
    root.mkdir()
    (root / "data").write_bytes(raw)
    with pytest.raises(ValueError, match="changed"):
        reader.read(registration("data", raw))


def test_registered_reader_applies_exact_safe_boundary_to_provenance(tmp_path):
    from tests_engine.test_aura_source_adapter import export
    result, _, _ = export(tmp_path / "sources")
    root = tmp_path / "data"
    root.mkdir()
    entry = result["enrollment_proposal"]
    (root / entry["relative_path"]).write_text(result["dataset_json"], encoding="utf-8")
    (root / entry["provenance"]["relative_path"]).write_text(result["provenance_json"], encoding="utf-8")
    reader = RegisteredDatasetReader(root)
    assert reader.read(entry).provenance_json == result["provenance_json"]
    (root / entry["provenance"]["relative_path"]).write_text(result["provenance_json"] + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="registration"):
        reader.read(entry)


@pytest.mark.parametrize("mode", ["posix", "native-handle-model"])
def test_provenance_directory_replacement_never_reads_outside_root(tmp_path, monkeypatch, mode):
    import os
    from tests_engine.test_aura_source_adapter import export
    from tests_engine.test_aura_worker_adapter import _NativeHandleWalkModel
    result, _, _ = export(tmp_path / "sources")
    root = tmp_path / "data"
    root.mkdir()
    inside = root / "sidecar"
    inside.mkdir()
    entry = result["enrollment_proposal"]
    entry["provenance"]["relative_path"] = "sidecar/provenance.json"
    (root / entry["relative_path"]).write_text(result["dataset_json"])
    (inside / "provenance.json").write_text(result["provenance_json"])
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "provenance.json").write_text(result["provenance_json"])
    reader = RegisteredDatasetReader(root)
    if mode == "native-handle-model":
        if os.name == "nt": pytest.skip("POSIX handle model; native Windows is tested separately")
        monkeypatch.setattr(os, "supports_dir_fd", set())
        reader._windows_handles = _NativeHandleWalkModel()
        reader._windows_root_identity = reader._data_root_identity
    elif os.name == "nt":
        pytest.skip("POSIX descriptor test")
    original = Path.is_file
    replaced = False
    def swap(path):
        nonlocal replaced
        answer = original(path)
        if path == inside / "provenance.json" and not replaced:
            inside.rename(root / "old-sidecar")
            try:
                inside.symlink_to(outside, target_is_directory=True)
            except OSError:
                pytest.skip("symlink creation unavailable")
            replaced = True
        return answer
    monkeypatch.setattr(Path, "is_file", swap)
    with pytest.raises((ValueError, OSError)):
        reader.read(entry)
    assert replaced


@pytest.mark.skipif(__import__("os").name != "nt", reason="requires actual Windows native handles")
def test_native_windows_reader_loads_both_v2_artifacts(tmp_path):
    from tests_engine.test_aura_source_adapter import export
    result, _, _ = export(tmp_path / "sources")
    root = tmp_path / "data"
    root.mkdir()
    entry = result["enrollment_proposal"]
    (root / entry["relative_path"]).write_text(result["dataset_json"], encoding="utf-8")
    (root / entry["provenance"]["relative_path"]).write_text(result["provenance_json"], encoding="utf-8")
    reader = RegisteredDatasetReader(root)
    assert reader._windows_handles is not None
    assert reader.read(entry).provenance_json == result["provenance_json"]
