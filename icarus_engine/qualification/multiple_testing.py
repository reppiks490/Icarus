"""Search-context-adjusted evidence for research candidates.

The platform could already record attempts and holdouts, but it had no code that
adjusted a result for how many things were tried.  This module supplies the three
standard pieces and nothing else:

* **Deflated Sharpe Ratio** — Bailey & López de Prado (2014), *The Deflated Sharpe
  Ratio: Correcting for Selection Bias, Backtest Overfitting, and Non-Normality*,
  Journal of Portfolio Management 40(5).  A Probabilistic Sharpe Ratio evaluated
  against the Sharpe one would expect from the best of ``N`` zero-skill trials.
* **Probability of Backtest Overfitting** — Bailey, Borwein, López de Prado &
  Zhu (2015), *The Probability of Backtest Overfitting*, Journal of Computational
  Finance.  Combinatorially Symmetric Cross-Validation (CSCV): split the track
  record into blocks, select on half, and measure how often the in-sample winner
  lands below the out-of-sample median.
* **Bootstrap Sharpe interval** — a seeded, deterministic percentile interval so a
  result can be reported with uncertainty instead of a point estimate.

Everything here is **advisory research evidence**.  Nothing in this module
promotes a candidate, mutates a strategy, authorizes a decision, or grants broker
access; the existing fail-closed promotion gates remain the only authority.

Sharpe ratios are per-period (the same frequency as the input returns).  Do not
feed an annualized Sharpe into the deflation: convert it back to per-period first,
or the benchmark and the estimator will be on different scales.
"""
from __future__ import annotations

import math
import random
import statistics
from itertools import combinations
from statistics import NormalDist

__all__ = [
    "MultipleTestingError",
    "sharpe_ratio",
    "expected_max_sharpe",
    "deflated_sharpe_ratio",
    "probability_of_backtest_overfitting",
    "bootstrap_sharpe_interval",
]

_EULER_GAMMA = 0.5772156649015329
_STD_NORMAL = NormalDist()
_LOGIT_CLAMP = 20.0


class MultipleTestingError(ValueError):
    """Raised when the evidence cannot be computed without inventing assumptions."""


def _series(values, name: str = "returns", minimum: int = 2) -> list[float]:
    try:
        out = [float(v) for v in values]
    except (TypeError, ValueError) as exc:
        raise MultipleTestingError(f"{name} must be a numeric sequence") from exc
    if len(out) < minimum:
        raise MultipleTestingError(f"{name} needs at least {minimum} observations")
    if any(not math.isfinite(v) for v in out):
        raise MultipleTestingError(f"{name} contains a non-finite value")
    return out


def _variance(xs: list[float]) -> float:
    mean = sum(xs) / len(xs)
    var = sum((x - mean) ** 2 for x in xs) / (len(xs) - 1)
    if var <= 0.0:
        raise MultipleTestingError("returns have zero variance; Sharpe is undefined")
    return var


def sharpe_ratio(returns) -> float:
    """Per-period sample Sharpe ratio (mean / sample standard deviation)."""
    r = _series(returns)
    return (sum(r) / len(r)) / math.sqrt(_variance(r))


def _moments(returns: list[float]) -> tuple[float, float]:
    """Return (skewness, Pearson kurtosis) using population moments."""
    n = len(returns)
    mean = sum(returns) / n
    m2 = sum((x - mean) ** 2 for x in returns) / n
    if m2 <= 0.0:
        raise MultipleTestingError("returns have zero variance; moments are undefined")
    m3 = sum((x - mean) ** 3 for x in returns) / n
    m4 = sum((x - mean) ** 4 for x in returns) / n
    return m3 / (m2 ** 1.5), m4 / (m2 * m2)


def expected_max_sharpe(trials: int, sharpe_dispersion: float) -> float:
    """Expected maximum of ``trials`` independent zero-skill Sharpe estimates.

    Eq. (5) of Bailey & López de Prado (2014).  With a single trial there is no
    maximum to correct for, so the hurdle is exactly zero.
    """
    if type(trials) is not int or trials < 1:
        raise MultipleTestingError("trials must be a positive integer")
    dispersion = float(sharpe_dispersion)
    if not math.isfinite(dispersion) or dispersion < 0.0:
        raise MultipleTestingError("sharpe_dispersion must be finite and non-negative")
    if trials == 1:
        return 0.0
    if dispersion == 0.0:
        # Identical trials are not zero-skill trials; the expected-maximum
        # approximation is undefined at zero dispersion and a zero hurdle would
        # manufacture confidence instead of correcting for selection.
        raise MultipleTestingError("sharpe_dispersion must be positive when trials > 1")
    upper = _STD_NORMAL.inv_cdf(1.0 - 1.0 / trials)
    upper_scaled = _STD_NORMAL.inv_cdf(1.0 - 1.0 / (trials * math.e))
    return dispersion * ((1.0 - _EULER_GAMMA) * upper + _EULER_GAMMA * upper_scaled)


def deflated_sharpe_ratio(
    returns,
    *,
    trials: int,
    trial_sharpes=None,
    sharpe_variance: float | None = None,
) -> dict:
    """Deflated Sharpe Ratio and its one-sided p-value.

    ``trial_sharpes`` is the preferred way to supply the cross-trial dispersion:
    pass the per-period Sharpe of every trial (including failed ones).  When only
    an aggregate is available, pass ``sharpe_variance``.  With more than one trial
    and neither input the function refuses to guess, because assuming a dispersion
    would manufacture the very hurdle the result is being tested against.
    """
    r = _series(returns, "returns", minimum=3)
    if type(trials) is not int or trials < 1:
        raise MultipleTestingError("trials must be a positive integer")

    if trials == 1 and (trial_sharpes is not None or sharpe_variance is not None):
        raise MultipleTestingError(
            "a single trial has no multiple-testing correction; omit trial_sharpes/sharpe_variance"
        )
    observed = sharpe_ratio(r)
    if trials == 1:
        hurdle = 0.0
    else:
        if trial_sharpes is not None and sharpe_variance is not None:
            raise MultipleTestingError("pass trial_sharpes or sharpe_variance, not both")
        if trial_sharpes is not None:
            sharpes = _series(trial_sharpes, "trial_sharpes", minimum=2)
            if len(sharpes) != trials:
                raise MultipleTestingError(
                    "trial_sharpes must contain exactly one per-period Sharpe per trial"
                )
            dispersion = math.sqrt(statistics.pvariance(sharpes))
        elif sharpe_variance is not None:
            variance = float(sharpe_variance)
            if not math.isfinite(variance) or variance < 0.0:
                raise MultipleTestingError("sharpe_variance must be finite and non-negative")
            dispersion = math.sqrt(variance)
        else:
            raise MultipleTestingError(
                "trials > 1 requires trial_sharpes or sharpe_variance; "
                "refusing to assume a dispersion"
            )
        if dispersion == 0.0:
            raise MultipleTestingError("cross-trial Sharpe dispersion must be positive for trials > 1")
        hurdle = expected_max_sharpe(trials, dispersion)

    skew, kurtosis = _moments(r)
    denominator = 1.0 - skew * observed + (kurtosis - 1.0) / 4.0 * observed * observed
    if denominator <= 0.0:
        raise MultipleTestingError("Sharpe estimator variance is non-positive")
    z = (observed - hurdle) * math.sqrt(len(r) - 1) / math.sqrt(denominator)
    dsr = _STD_NORMAL.cdf(z)
    return {
        "sharpe_per_period": observed,
        "deflated_hurdle": hurdle,
        "deflated_sharpe_ratio": dsr,
        "p_value": 1.0 - dsr,
        "trials": trials,
        "observations": len(r),
        "skewness": skew,
        "kurtosis": kurtosis,
        "authority": "advisory_research_evidence_only",
    }


def _block_sums(series: list[float], partitions: int) -> tuple[list[float], list[float]]:
    size = len(series) // partitions
    sums, squares = [], []
    for block in range(partitions):
        chunk = series[block * size:(block + 1) * size]
        sums.append(sum(chunk))
        squares.append(sum(x * x for x in chunk))
    return sums, squares


def _sharpe_from_sums(count: int, total: float, total_sq: float) -> float | None:
    mean = total / count
    variance = total_sq / count - mean * mean
    if variance <= 0.0 or not math.isfinite(variance):
        return None
    return mean / math.sqrt(variance)


def _combined(sums: list[float], squares: list[float], blocks) -> tuple[float, float]:
    return (sum(sums[b] for b in blocks), sum(squares[b] for b in blocks))


def probability_of_backtest_overfitting(returns_by_strategy, *, partitions: int = 16) -> dict:
    """CSCV probability that the in-sample winner underperforms out of sample.

    ``returns_by_strategy`` is a sequence of equally long return series, one per
    trial.  ``partitions`` must be even and divide the track-record length.  A
    value near 0.5 is what selection on pure noise produces; a low value means the
    ranking persists out of sample, not that the strategy is profitable.
    """
    series = [_series(row, f"strategy[{i}]", minimum=8) for i, row in enumerate(returns_by_strategy)]
    if len(series) < 2:
        raise MultipleTestingError("at least two strategies are required")
    length = len(series[0])
    if any(len(row) != length for row in series):
        raise MultipleTestingError("all strategy series must have the same length")
    if type(partitions) is not int or partitions < 4 or partitions % 2:
        raise MultipleTestingError("partitions must be an even integer >= 4")
    if length % partitions:
        raise MultipleTestingError("track-record length must be divisible by partitions")
    if partitions >= length:
        raise MultipleTestingError("partitions must be smaller than the track record")

    sums, squares = zip(*(_block_sums(row, partitions) for row in series))
    size = length // partitions
    half = partitions // 2
    logs: list[float] = []
    skipped = 0
    for inside in combinations(range(partitions), half):
        outside = tuple(b for b in range(partitions) if b not in inside)
        ins, outs = [], []
        for j in range(len(series)):
            in_total, in_sq = _combined(sums[j], squares[j], inside)
            out_total, out_sq = _combined(sums[j], squares[j], outside)
            ins.append(_sharpe_from_sums(size * half, in_total, in_sq))
            outs.append(_sharpe_from_sums(size * half, out_total, out_sq))
        if any(v is None for v in ins) or any(v is None for v in outs):
            skipped += 1
            continue
        best = max(range(len(series)), key=lambda j: ins[j])
        chosen = outs[best]
        worse = sum(1 for j, value in enumerate(outs) if j != best and value < chosen)
        equal = sum(1 for j, value in enumerate(outs) if j != best and value == chosen)
        relative_rank = (worse + 0.5 * equal) / (len(series) - 1)
        if relative_rank <= 0.0:
            logit = -_LOGIT_CLAMP
        elif relative_rank >= 1.0:
            logit = _LOGIT_CLAMP
        else:
            logit = math.log(relative_rank / (1.0 - relative_rank))
        logs.append(logit)

    total_splits = len(logs) + skipped
    if len(logs) < max(10, total_splits // 2):
        raise MultipleTestingError(
            f"too few splits produced a defined out-of-sample Sharpe "
            f"({len(logs)}/{total_splits}); PBO is not estimable"
        )
    overfit = sum(1 for value in logs if value <= 0.0) / len(logs)
    return {
        "pbo": overfit,
        "splits": len(logs),
        "skipped_splits": skipped,
        "partitions": partitions,
        "strategies": len(series),
        "observations": length,
        "authority": "advisory_research_evidence_only",
    }


def _quantile(sorted_values: list[float], q: float) -> float:
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = q * (len(sorted_values) - 1)
    low = int(math.floor(position))
    high = min(low + 1, len(sorted_values) - 1)
    weight = position - low
    return sorted_values[low] * (1.0 - weight) + sorted_values[high] * weight


def bootstrap_sharpe_interval(
    returns,
    *,
    n_boot: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> dict:
    """Seeded percentile bootstrap interval for the per-period Sharpe ratio.

    Observations are resampled i.i.d., which is the usual assumption for bar or trade
    returns.  Serially correlated returns make this interval too narrow; use a block
    bootstrap for those series.  The interval is descriptive evidence, not a test of
    profitability.
    """
    r = _series(returns, "returns", minimum=3)
    if type(n_boot) is not int or n_boot < 100:
        raise MultipleTestingError("n_boot must be an integer >= 100")
    level = float(confidence)
    if not 0.0 < level < 1.0:
        raise MultipleTestingError("confidence must be between 0 and 1")
    if type(seed) is not int:
        raise MultipleTestingError("seed must be an integer")
    rng = random.Random(seed)
    draws: list[float] = []
    n = len(r)
    for _ in range(n_boot):
        sample = [r[rng.randrange(n)] for _ in range(n)]
        try:
            draws.append(sharpe_ratio(sample))
        except MultipleTestingError:
            continue
    if len(draws) < n_boot // 2:
        raise MultipleTestingError("bootstrap produced too few defined Sharpe estimates")
    draws.sort()
    tail = (1.0 - level) / 2.0
    return {
        "sharpe_per_period": sharpe_ratio(r),
        "lower": _quantile(draws, tail),
        "upper": _quantile(draws, 1.0 - tail),
        "confidence": level,
        "n_boot": n_boot,
        "seed": seed,
        "authority": "advisory_research_evidence_only",
    }
