"""Crash/recovery boundary: never append onto unverified journal bytes."""
import os

import pytest

from icarus_futures.journal import Journal, JournalCorrupt


@pytest.mark.parametrize("suffix", [b'{"kind":', b'\xff'])
def test_uncommitted_tail_preserved_and_blocks_append(tmp_path, suffix):
    path = tmp_path / "journal.jsonl"
    journal = Journal(str(path))
    first = journal.append("intent", {"id": "one"})
    with path.open("ab") as stream:
        stream.write(suffix)
    before = path.read_bytes()

    recovered = Journal(str(path))
    assert recovered.torn_tail
    assert recovered.replay() == [first]
    with pytest.raises(JournalCorrupt):
        recovered.append("intent", {"id": "two"})
    assert path.read_bytes() == before


def test_complete_record_without_final_newline_cannot_be_extended(tmp_path):
    path = tmp_path / "journal.jsonl"
    j = Journal(str(path))
    first = j.append("intent", {"id": "one"})
    path.write_bytes(path.read_bytes().removesuffix(b"\n"))
    before = path.read_bytes()

    recovered = Journal(str(path))
    assert recovered.replay() == [first]
    assert recovered.torn_tail
    with pytest.raises(JournalCorrupt):
        recovered.append("intent", {"id": "two"})
    assert path.read_bytes() == before


def test_newline_terminated_corruption_is_not_a_torn_write(tmp_path):
    path = tmp_path / "journal.jsonl"
    j = Journal(str(path))
    j.append("intent", {"id": "one"})
    with path.open("ab") as stream:
        stream.write(b'not-json\n')
    before = path.read_bytes()
    with pytest.raises(JournalCorrupt):
        Journal(str(path))
    assert path.read_bytes() == before


def test_uncertain_fsync_blocks_further_append(tmp_path, monkeypatch):
    path = tmp_path / "journal.jsonl"
    j = Journal(str(path))
    j.append("intent", {"id": "one"})

    def failed_sync(fd):
        raise OSError("simulated durability failure")

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", failed_sync)
        with pytest.raises(OSError):
            j.append("intent", {"id": "uncertain"})
    before = path.read_bytes()
    assert j.torn_tail
    with pytest.raises(JournalCorrupt):
        j.append("intent", {"id": "three"})
    assert path.read_bytes() == before


def test_valid_journal_recovery_can_append(tmp_path):
    path = tmp_path / "journal.jsonl"
    j = Journal(str(path))
    first = j.append("intent", {"id": "one"})
    recovered = Journal(str(path))
    second = recovered.append("intent", {"id": "two"})
    assert recovered.replay() == [first, second]
    assert second["prev"] == first["hash"]
