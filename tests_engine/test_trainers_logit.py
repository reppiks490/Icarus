"""Determinism and boundary tests for the logistic trainer baseline."""
from __future__ import annotations

import random

import pytest

from icarus_engine.spec import FEATURE_KEYS
from icarus_engine.trainers import logit


def _rows(n=40, seed=7):
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        x = {key: rng.uniform(-2, 2) for key in FEATURE_KEYS}
        signal = sum(x[key] for key in FEATURE_KEYS[:3]) + rng.uniform(-0.2, 0.2)
        rows.append({"x": x, "y": 1 if signal > 0 else -1})
    return rows


def test_fit_requires_a_minimum_sample_and_returns_the_declared_shape():
    with pytest.raises(ValueError):
        logit.fit(_rows(19))
    model = logit.fit(_rows())
    assert model["features"] == list(FEATURE_KEYS)
    assert model["slot"] == "logit"
    assert len(model["w"]) == len(FEATURE_KEYS) + 1
    sign, probability = logit.predict_sign(model, _rows()[0])
    assert sign in (-1, 1)
    assert 0.0 <= probability <= 1.0


def test_accuracy_is_none_without_rows_and_a_fraction_with_rows():
    model = logit.fit(_rows())
    assert logit.accuracy(model, []) is None
    value = logit.accuracy(model, _rows(10))
    assert value is not None and 0.0 <= value <= 1.0


def test_newton_fit_is_deterministic_and_marks_its_method():
    rows = _rows()
    first = logit.fit_newton(rows)
    second = logit.fit_newton(rows)
    assert first["fit"] == "newton"
    assert first["w"] == second["w"]
    sign, probability = logit.predict_sign(first, rows[0])
    assert sign in (-1, 1)
    assert 0.0 <= probability <= 1.0
