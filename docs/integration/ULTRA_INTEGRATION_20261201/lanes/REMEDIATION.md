# Lane remediation proposals

These are proposed changes for the unmerged lane branches. They are **not
applied** here: the lanes are owner-held and this branch does not merge or edit
them. The selected tests and reproductions are in `TEST_RESULTS.md`.

## RELIABILITY `6cd1a777` — reject DNS-looking `127.*`

Current:

```python
def _is_loopback(host: str) -> bool:
    host = (host or "").strip().lower()
    return host in {"localhost", "::1", "[::1]"} or host.startswith("127.")
```

Confirmed defect: `_is_loopback("127.evil.example")` and
`_is_loopback("127.0.0.999")` both return true. The non-loopback/default-secret
guard can therefore be bypassed by a deployment using such a host.

Proposed:

```python
import ipaddress

def _is_loopback(host: str) -> bool:
    value = (host or "").strip().lower()
    if value == "localhost":
        return True
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]
    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        return False
```

Add regression cases to `tests_engine/test_bridge_ingress.py`:

```python
@pytest.mark.parametrize("host", ["127.evil.example", "127.0.0.999", "0.0.0.0"])
def test_loopback_rejects_dns_lookalikes_and_non_loopback(host):
    assert webhook._is_loopback(host) is False

@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]"])
def test_loopback_accepts_real_loopback(host):
    assert webhook._is_loopback(host) is True
```

Then rerun the 11-file RELIABILITY set (95 passed) plus the new cases.

## SCIENCE `0b42dcaf` — zero-variance floating-point fail-open

Confirmed failure: `paired_test([-0.1] * 10)["p"]` is `0.0`, not `1.0`.
The mean leaves ~`1.4e-17` deviations; `se > 0` defeats the intended
`se == 0` fail-closed branch.

Proposed and verified in `icarus_engine/trainers/metrics.py`:

```python
dev = [x - mean for x in d]
if max(d) == min(d):
    return {"n": n, "mean": mean, "se": 0.0, "lag": lag, "z": None, "p": 1.0}
var = sum(v * v for v in dev) / n
for k in range(1, min(lag, n - 1) + 1):
    var += 2 * (1 - k / (lag + 1)) * sum(dev[t] * dev[t - k] for t in range(k, n)) / n
se = math.sqrt(max(var, 0.0) / n)
```

This detects exact constancy rather than applying a magnitude tolerance, so it
cannot mask a materially varying difference at large values. The focused
regression passed and the full selected set became **274 passed, 2 skipped** in
a scratch copy. Keep `test_constant_loss_differences_are_not_certainty` as the
regression.

## DATA `47c1ab68` — Windows path-separator test defect

The initial `test_index_lists_every_mirrored_record` failure was **not** an
index/record mismatch. `INDEX.json` and the tree both contain 12 events; the
test compared `str(path.relative_to(...))` (backslashes on Windows) with POSIX
paths. Replace the three occurrences with:

```python
path.relative_to(BUS.parents[1]).as_posix()
```

The full selected eight-file group then produced **218 passed**. Do not
regenerate the index; fix the test portability and rerun the full 259-test lane
set before porting.

## Status

No fix above is applied to a lane in this branch. All lanes remain unmerged;
`execution_authorized=false`; live broker arming remains disabled.
