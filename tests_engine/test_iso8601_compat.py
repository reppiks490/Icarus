import pytest

from icarus_engine.iso8601 import parse_isoformat


@pytest.mark.parametrize(
    ("value", "microsecond"),
    [
        ("2026-01-01T00:00:01.5+00:00", 500000),
        ("2026-01-01T00:00:01.10+00:00", 100000),
        ("2026-10-10T10:00:00.000001Z", 1),
        ("2023-11-14T22:13:20.000000001Z", 0),
    ],
)
def test_fraction_is_normalized_for_the_python_310_grammar(value, microsecond):
    assert parse_isoformat(value).microsecond == microsecond


def test_colonless_offset_is_the_same_instant_as_z():
    assert parse_isoformat("2023-11-14T17:13:20-0500") == parse_isoformat(
        "2023-11-14T22:13:20Z"
    )

