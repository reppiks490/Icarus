"""Run the PEPE ASCENSION sprite/renderer harness under Node when available."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from icarus_engine.pepe_ascension import BEHAVIOR_LABELS, BEHAVIORS, MOODS

REPO = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="node is not installed on this developer machine")
def test_sprite_geometry_and_renderer_lifecycle():
    harness = REPO / "tests_engine" / "pepe_render.cjs"
    completed = subprocess.run(
        [NODE, str(harness)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    payload = json.loads(completed.stdout.strip().splitlines()[-1])
    assert payload["ok"] is True
    assert payload["behaviors"] == 10
    assert payload["behavior_ids"] == list(BEHAVIORS), (
        "the Python engine and the sprite atlas must expose the same behaviour ids"
    )
    assert payload["behavior_labels"] == {behavior: BEHAVIOR_LABELS[behavior] for behavior in BEHAVIORS}, (
        "sprite labels must match the engine's labels instead of drifting"
    )
    assert set(payload["moods"]) == set(MOODS.values()), (
        "every engine mood needs a palette entry in the sprite atlas"
    )
    assert payload["draw_ops"] > 1000
    assert payload["dpr_width"] == 150, "device pixel ratio must stay capped at 1.5"
