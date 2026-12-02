# Claude (Opus 5.5) — 2026-09-27. Holdout metrics shared by every slot and every validator.
from __future__ import annotations
import math
import statistics

ALPHA = 0.05      # one-sided significance a challenger needs against each baseline
_EPS = 1e-15

def row_loss(p, y):
    p = min(max(p, _EPS), 1 - _EPS)
    return -math.log(p) if y > 0 else -math.log(1 - p)

def logloss(ps, ys):
    return sum(row_loss(p, y) for p, y in zip(ps, ys)) / len(ps)

def sign_accuracy(ps, ys):
    return sum(1 for p, y in zip(ps, ys) if (1 if p >= 0.5 else -1) == y) / len(ys)

def incremental_status(model_ll, baseline_ll, null_ll):
    return "PASS" if model_ll < baseline_ll and model_ll < null_ll else "FAIL"

def paired_test(d, lag=None, minimum_lag=0):
    """One-sided test that mean(d) < 0 for per-row loss differences (model minus baseline). Rows next to each other
    share features, so the variance of the mean uses Newey-West with at least the usual lag floor(4 (n/100)^(2/9)).
    ``minimum_lag`` supports additional known serial dependence, such as overlapping input windows. A single
    observation cannot establish a sign, so it reports p=1 rather than a zero-variance certainty."""
    n = len(d)
    mean = sum(d) / n if n else 0.0
    if isinstance(minimum_lag, bool) or not isinstance(minimum_lag, int) or minimum_lag < 0:
        raise ValueError("minimum_lag must be a non-negative integer")
    if n < 2:
        return {"n": n, "mean": mean, "se": 0.0, "lag": 0, "z": None, "p": 1.0}
    lag = int(4 * (n / 100) ** (2 / 9)) if lag is None else lag
    lag = max(lag, minimum_lag)
    dev = [x - mean for x in d]
    # ``pvariance`` uses exact arithmetic for the constant case; a plain
    # floating-point sum leaves a tiny non-zero variance for [-0.1] * n and
    # turns a no-information series into astronomical certainty.
    var = float(statistics.pvariance(d))
    if var > 0:
        for k in range(1, min(lag, n - 1) + 1):
            var += 2 * (1 - k / (lag + 1)) * sum(dev[t] * dev[t - k] for t in range(k, n)) / n
    se = math.sqrt(max(var, 0.0) / n)
    if se > 0:
        z = mean / se
        p = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
    else:
        # Identical differences estimate no variance; that is insufficient evidence,
        # not infinite certainty in the sign of the mean.
        z, p = None, 1.0
    return {"n": n, "mean": mean, "se": se, "lag": lag, "z": z, "p": p}

def _cluster_totals(values, clusters, name):
    """Sum rows that share a decision into one contribution, preserving chronological order."""
    if len(clusters) != len(values):
        raise ValueError(f"{name} must have one entry per row")
    order, sums = [], {}
    for value, key in zip(values, clusters):
        try:
            hash(key)
        except TypeError as exc:
            raise ValueError(f"{name} entries must be hashable") from exc
        if key not in sums:
            order.append(key)
            sums[key] = 0.0
        sums[key] += value
    return [sums[key] for key in order], len(order)


def significance(ps, base_ps, null_p, ys, baseline, *, minimum_lag=0, clusters=None):
    """Paired tests of the model's per-row holdout loss against a baseline's and the constant null's.

    ``clusters`` names the decision each row belongs to (for the pooled ranker, the
    decision timestamp). Same-decision rows are summed and rescaled by decisions/rows, so
    the series mean remains the reported row-weighted mean loss difference while one
    decision contributes one observation to the variance. The Newey-West lag then runs
    over that ordered decision series.
    """
    model = [row_loss(p, y) for p, y in zip(ps, ys)]
    vs_base_d = [m - row_loss(b, y) for m, b, y in zip(model, base_ps, ys)]
    vs_null_d = [m - row_loss(null_p, y) for m, y in zip(model, ys)]
    cluster_count = None
    if clusters is not None:
        base_totals, cluster_count = _cluster_totals(vs_base_d, clusters, "clusters")
        null_totals, _ = _cluster_totals(vs_null_d, clusters, "clusters")
        # One decision is one observation; scaling by decisions/rows keeps the mean
        # equal to the row-weighted loss difference the artifact reports.
        scale = cluster_count / len(ps)
        vs_base_d = [total * scale for total in base_totals]
        vs_null_d = [total * scale for total in null_totals]
    vs_base = paired_test(vs_base_d, minimum_lag=minimum_lag)
    vs_null = paired_test(vs_null_d, minimum_lag=minimum_lag)
    report = {"method": "paired per-row log loss, one-sided, Newey-West", "alpha": ALPHA,
              "minimum_lag": minimum_lag, "rows": len(ps),
              f"vs_{baseline}": vs_base, "vs_null": vs_null,
              "significant": vs_base["p"] < ALPHA and vs_null["p"] < ALPHA}
    if cluster_count is not None:
        report["clusters"] = cluster_count
        report["cluster_key"] = "decision_ts"
    return report
