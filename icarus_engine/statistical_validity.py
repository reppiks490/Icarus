"""Deterministic research-validity diagnostics; never execution authority.

These helpers quantify selection and sampling risk. They are offline research
diagnostics only: no function here authorizes a trade, a production decision, a
provider call, or promotion of a strategy. Callers must still preserve the
repository's separate holdout, licensing and execution gates.
"""
from __future__ import annotations

from itertools import combinations
import math
import random
from statistics import NormalDist, fmean, stdev
from typing import Iterable, Mapping, Optional, Sequence

_EULER_GAMMA = 0.5772156649015329
_NORMAL = NormalDist()
STATISTICAL_GATE_SCHEMA = "icarus.statistical-validity-gate/1"


def _finite(value, name: str) -> float:
    if isinstance(value, bool) or type(value) not in (int, float):
        raise ValueError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    return number


def _positive_int(value, name: str, *, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")
    return value


def _mapping_rows(attempts: Iterable[Mapping]) -> list[Mapping]:
    try:
        rows = list(attempts)
    except TypeError:
        raise ValueError("attempts must be an iterable of mappings") from None
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ValueError(f"attempt {index} must be a mapping")
    return rows


def deflated_sharpe_ratio(
    observed_sharpe: float,
    trial_count: int,
    sharpe_variance: float,
    sample_size: int,
    *,
    skew: float = 0.0,
    kurtosis: float = 3.0,
    confidence: float = 0.95,
) -> dict:
    """Return the Deflated Sharpe Ratio and its selection threshold.

    The expected maximum Sharpe under the null is the Bailey/López de Prado
    approximation for ``trial_count`` independent trials with variance
    ``sharpe_variance``. A single trial is treated as having no selection
    threshold (0.0), which preserves the unadjusted probabilistic Sharpe ratio.
    ``kurtosis`` is raw (non-excess) kurtosis; 3.0 is normal.

    This is a research diagnostic only and never an execution authorization.
    """
    sr = _finite(observed_sharpe, "observed_sharpe")
    variance = _finite(sharpe_variance, "sharpe_variance")
    skewness = _finite(skew, "skew")
    kurt = _finite(kurtosis, "kurtosis")
    level = _finite(confidence, "confidence")
    trials = _positive_int(trial_count, "trial_count")
    observations = _positive_int(sample_size, "sample_size", minimum=2)
    if variance < 0:
        raise ValueError("sharpe_variance must be >= 0")
    if kurt < 1:
        raise ValueError("kurtosis must be >= 1 (raw kurtosis)")
    if not 0 < level < 1:
        raise ValueError("confidence must be between 0 and 1")

    if trials == 1:
        expected_max = 0.0
    else:
        # Expected maximum of N standard-normal draws, scaled by the
        # cross-trial Sharpe dispersion.
        z1 = _NORMAL.inv_cdf(1.0 - 1.0 / trials)
        z2 = _NORMAL.inv_cdf(1.0 - 1.0 / (trials * math.e))
        expected_max = math.sqrt(variance) * (
            (1.0 - _EULER_GAMMA) * z1 + _EULER_GAMMA * z2
        )

    adjustment = 1.0 - skewness * sr + ((kurt - 1.0) / 4.0) * sr * sr
    if adjustment <= 0 or not math.isfinite(adjustment):
        raise ValueError("skew/kurtosis make the Sharpe variance adjustment non-positive")
    z_score = (sr - expected_max) * math.sqrt(observations - 1) / math.sqrt(adjustment)
    dsr = _NORMAL.cdf(z_score)
    return {
        "observed_sharpe": sr,
        "trial_count": trials,
        "sharpe_variance": variance,
        "sample_size": observations,
        "skew": skewness,
        "kurtosis": kurt,
        "expected_max_sharpe": expected_max,
        "deflated_sharpe": dsr,
        "confidence": level,
        "passes": dsr >= level,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def _return_series(returns_by_config: Mapping[str, Sequence[float]]) -> tuple[list[str], list[list[float]], int]:
    if not isinstance(returns_by_config, Mapping) or len(returns_by_config) < 2:
        raise ValueError("returns_by_config must contain at least two configs")
    names = list(returns_by_config)
    series: list[list[float]] = []
    length = None
    for name in names:
        if type(name) is not str or not name.strip():
            raise ValueError("config names must be non-empty strings")
        values = returns_by_config[name]
        if type(values) not in (list, tuple) or not values:
            raise ValueError(f"returns for {name!r} must be a non-empty list or tuple")
        row = [_finite(value, f"returns[{name!r}]") for value in values]
        if len(row) < 2:
            raise ValueError(f"returns for {name!r} need at least two observations")
        if stdev(row) == 0:
            raise ValueError(
                f"returns for {name!r} have zero dispersion; Sharpe/PBO is undefined"
            )
        if length is None:
            length = len(row)
        elif len(row) != length:
            raise ValueError("all return series must have the same length")
        series.append(row)
    return names, series, int(length)


def _sharpe(values: Sequence[float]) -> Optional[float]:
    if len(values) < 2:
        return None
    dispersion = stdev(values)
    if dispersion == 0:
        return None
    return fmean(values) / dispersion


def cscv_pbo(
    returns_by_config: Mapping[str, Sequence[float]],
    *,
    partitions: int = 8,
    max_combinations: int = 20000,
) -> dict:
    """Estimate Probability of Backtest Overfitting with CSCV.

    Time is split into ``partitions`` contiguous blocks. For every symmetric
    half-block split, the config with the best in-sample Sharpe is selected and
    its out-of-sample rank is recorded. PBO is the fraction of splits where the
    selected config ranks in the worse half out of sample. A high PBO is a
    warning, not proof of overfitting or permission to trade.

    The function returns deterministic counts and selected-config frequencies.
    It performs no I/O and has no execution authority.
    """
    names, series, length = _return_series(returns_by_config)
    parts = _positive_int(partitions, "partitions", minimum=4)
    maximum = _positive_int(max_combinations, "max_combinations")
    if parts % 2:
        raise ValueError("partitions must be even")
    if length < 2 * parts:
        raise ValueError("each return series needs at least two observations per partition")
    if length % parts:
        raise ValueError("return series length must be divisible by partitions")
    split_count = math.comb(parts, parts // 2)
    if split_count > maximum:
        raise ValueError(
            f"CSCV would evaluate {split_count} splits, above max_combinations={maximum}"
        )

    blocks = []
    for index in range(parts):
        start = index * length // parts
        end = (index + 1) * length // parts
        blocks.append(range(start, end))
    series_by_name = dict(zip(names, series))
    positions = {name: index for index, name in enumerate(names)}
    selections = {name: 0 for name in names}
    overfit = 0
    split_total = 0
    degenerate = 0
    selected_ranks = []
    for in_sample in combinations(range(parts), parts // 2):
        in_set = set(in_sample)
        out_sample = tuple(index for index in range(parts) if index not in in_set)
        is_values = {
            name: [value for block in in_sample for value in (series_by_name[name][i] for i in blocks[block])]
            for name in names
        }
        oos_values = {
            name: [value for block in out_sample for value in (series_by_name[name][i] for i in blocks[block])]
            for name in names
        }
        is_scores = {name: _sharpe(is_values[name]) for name in names}
        oos_scores = {name: _sharpe(oos_values[name]) for name in names}
        if any(score is None for score in (*is_scores.values(), *oos_scores.values())):
            # A constant block has an undefined Sharpe. Skipping the split is
            # honest but means PBO is not defined over the full split set.
            degenerate += 1
            continue
        selected = max(names, key=lambda name: is_scores[name])
        selections[selected] += 1
        ranked = sorted(names, key=lambda name: (-oos_scores[name], positions[name]))
        rank = ranked.index(selected) + 1
        selected_ranks.append(rank)
        if rank > len(names) / 2:
            overfit += 1
        split_total += 1

    if split_total == 0:
        raise ValueError(
            "zero dispersion in every CSCV split; Sharpe/PBO is undefined"
        )

    return {
        # A partial split set cannot support a full-sample PBO estimate.
        "pbo": (overfit / split_total) if degenerate == 0 else None,
        "pbo_defined": degenerate == 0,
        "overfit_splits": overfit,
        "split_count": split_total,
        "degenerate_splits": degenerate,
        "selected_counts": selections,
        "mean_selected_oos_rank": fmean(selected_ranks),
        "configs": tuple(names),
        "partitions": parts,
        "observations": length,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def bootstrap_mean_interval(
    values: Sequence[float],
    *,
    samples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> dict:
    """Return a deterministic percentile bootstrap interval for the mean.

    The bootstrap is a sampling diagnostic, not a claim of causality or live
    performance. ``seed`` makes the result reproducible. This function has no
    execution authority.
    """
    if type(values) not in (list, tuple) or not values:
        raise ValueError("values must be a non-empty list or tuple")
    observed = [_finite(value, "value") for value in values]
    draws = _positive_int(samples, "samples", minimum=1)
    level = _finite(confidence, "confidence")
    if not 0 < level < 1:
        raise ValueError("confidence must be between 0 and 1")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    if samples > 100000:
        raise ValueError("samples must be <= 100000")

    generator = random.Random(seed)
    means = []
    count = len(observed)
    for _ in range(draws):
        means.append(fmean(observed[generator.randrange(count)] for _ in range(count)))
    means.sort()
    tail = (1.0 - level) / 2.0
    lower = means[max(0, int(tail * draws))]
    upper = means[min(draws - 1, int((1.0 - tail) * draws) - 1)]
    return {
        "mean": fmean(observed),
        "lower": lower,
        "upper": upper,
        "confidence": level,
        "samples": draws,
        "seed": seed,
        "observations": count,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def family_search_burden(
    attempts: Iterable[Mapping],
    *,
    evaluated_statuses: Sequence[str] = ("passed", "rejected", "failed", "invalidated"),
) -> dict:
    """Summarize the search burden of one hypothesis family.

    Each attempt must provide a non-empty ``config_hash`` (or
    ``feature_config_hash``) and a non-empty ``dataset_snapshot_hashes``
    sequence. Repeated attempts on the same config/dataset still count. This is
    accounting evidence only; it does not authorize holdout reuse or execution.
    """
    rows = _mapping_rows(attempts)
    if type(evaluated_statuses) not in (list, tuple):
        raise ValueError("evaluated_statuses must be a list or tuple")
    evaluated = set()
    for status in evaluated_statuses:
        if type(status) is not str or not status.strip():
            raise ValueError("evaluated_statuses entries must be non-empty strings")
        evaluated.add(status)

    configs = set()
    datasets = set()
    evaluated_attempts = 0
    for index, row in enumerate(rows):
        config = row.get("config_hash", row.get("feature_config_hash"))
        if type(config) is not str or not config.strip():
            raise ValueError(f"attempt {index} needs a non-empty config hash")
        hashes = row.get("dataset_snapshot_hashes")
        if type(hashes) not in (list, tuple) or not hashes:
            raise ValueError(f"attempt {index} needs dataset_snapshot_hashes")
        for value in hashes:
            if type(value) is not str or not value.strip():
                raise ValueError(f"attempt {index} has an invalid dataset snapshot hash")
            datasets.add(value)
        configs.add(config)
        if row.get("status") in evaluated:
            evaluated_attempts += 1

    correction_required = len(configs) > 1 or evaluated_attempts > 1
    if not rows:
        reason = "no_recorded_attempts"
    elif correction_required:
        reason = "multiple_search_paths"
    elif len(rows) == 1:
        reason = "single_recorded_attempt"
    else:
        reason = "single_effective_evaluation"
    return {
        "attempts_total": len(rows),
        "distinct_configs": len(configs),
        "distinct_datasets": len(datasets),
        "evaluated_attempts": evaluated_attempts,
        "correction_required": correction_required,
        "reason": reason,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def parameter_neighborhood_stability(
    parameters: Sequence[float],
    performance: Sequence[float],
    *,
    neighborhood: int = 1,
) -> dict:
    """Describe whether the selected parameter point is a stable local optimum.

    ``parameters`` must be an ordered, strictly increasing grid and
    ``performance`` must have the same length. The selected point is the first
    maximum. A point is reported as stable only when it is interior, strictly
    above both immediate neighbors, has a positive left slope, a negative right
    slope, and negative local curvature. A boundary maximum or a plateau is not
    stable even when it has the highest observed value.

    This is a promotion diagnostic, not an execution or production decision.
    """
    params = [_finite(value, "parameters") for value in _sequence(parameters, "parameters")]
    values = [_finite(value, "performance") for value in _sequence(performance, "performance")]
    if len(params) != len(values):
        raise ValueError("parameters and performance must have the same length")
    if len(params) < 3:
        raise ValueError("at least three parameter points are required")
    if any(right <= left for left, right in zip(params, params[1:])):
        raise ValueError("parameters must be strictly increasing")
    width = _positive_int(neighborhood, "neighborhood")
    if width >= len(params):
        raise ValueError("neighborhood must be smaller than the parameter grid")

    best_index = max(range(len(values)), key=lambda index: values[index])
    best = values[best_index]
    immediate = [index for index in (best_index - 1, best_index + 1)
                 if 0 <= index < len(values)]
    neighbor_slice = values[max(0, best_index - width):best_index] + values[
        best_index + 1:best_index + width + 1
    ]
    is_interior = best_index > 0 and best_index < len(values) - 1
    is_local_max = all(best > values[index] for index in immediate)

    left_slope = right_slope = curvature = None
    if is_interior:
        left_width = params[best_index] - params[best_index - 1]
        right_width = params[best_index + 1] - params[best_index]
        left_slope = (best - values[best_index - 1]) / left_width
        right_slope = (values[best_index + 1] - best) / right_width
        curvature = (right_slope - left_slope) / ((left_width + right_width) / 2.0)

    stable = bool(
        is_interior
        and is_local_max
        and left_slope is not None
        and right_slope is not None
        and curvature is not None
        and left_slope > 0
        and right_slope < 0
        and curvature < 0
    )
    return {
        "best_index": best_index,
        "best_parameter": params[best_index],
        "best_performance": best,
        "sample_count": len(values),
        "neighborhood": width,
        "neighborhood_mean": fmean(neighbor_slice),
        "neighborhood_dispersion": stdev(neighbor_slice) if len(neighbor_slice) > 1 else 0.0,
        "left_slope": left_slope,
        "right_slope": right_slope,
        "curvature": curvature,
        "is_interior": is_interior,
        "is_local_max": is_local_max,
        "stable_local_optimum": stable,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def regime_holdout_matrix(
    regimes: Sequence[str],
    performance: Sequence[float],
    *,
    min_samples: int = 1,
) -> dict:
    """Report per-regime performance without pooling unlike regimes.

    ``regimes`` and ``performance`` are parallel sequences. Each regime is
    summarized from its own observations; the worst regime is the one with the
    lowest mean, with ties resolved by first appearance. Regimes below
    ``min_samples`` are listed rather than silently pooled into another regime.

    This is a research diagnostic only and never an execution authorization.
    """
    labels = list(_sequence(regimes, "regimes"))
    values = [_finite(value, "performance") for value in _sequence(performance, "performance")]
    if len(labels) != len(values):
        raise ValueError("regimes and performance must have the same length")
    minimum = _positive_int(min_samples, "min_samples")
    if len(values) < minimum:
        raise ValueError("at least min_samples observations are required")
    for index, label in enumerate(labels):
        if type(label) is not str or not label.strip():
            raise ValueError(f"regime {index} must be a non-empty string")

    order = []
    grouped = {}
    for label, value in zip(labels, values):
        if label not in grouped:
            grouped[label] = []
            order.append(label)
        grouped[label].append(value)

    means = {label: fmean(grouped[label]) for label in order}
    worst_regime = min(order, key=lambda label: (means[label], order.index(label)))
    return {
        "regime_count": len(order),
        "sample_count": len(values),
        "regime_sample_counts": {label: len(grouped[label]) for label in order},
        "regime_means": means,
        "under_sampled_regimes": [label for label in order if len(grouped[label]) < minimum],
        "worst_regime": worst_regime,
        "worst_regime_mean": means[worst_regime],
        "worst_observation": min(values),
        "min_samples": minimum,
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def negative_control_check(
    candidate: Sequence[float],
    control: Sequence[float],
    *,
    permutations: int = 1000,
    seed: int = 0,
    alpha: float = 0.05,
) -> dict:
    """Run a deterministic label-permutation test against a negative control.

    The observed statistic is the candidate mean minus the control mean. Labels
    are shuffled ``permutations`` times with a fixed seed, preserving the two
    group sizes. A candidate is distinguishable only when the two-sided
    permutation p-value is below ``alpha``. An indistinguishable candidate is a
    warning that the apparent performance may be noise, not evidence of alpha.

    This function has no execution or production authority.
    """
    observed_values = [_finite(value, "candidate") for value in _sequence(candidate, "candidate")]
    control_values = [_finite(value, "control") for value in _sequence(control, "control")]
    if len(observed_values) < 2:
        raise ValueError("candidate needs at least two observations")
    if len(control_values) < 2:
        raise ValueError("control needs at least two observations")
    draws = _positive_int(permutations, "permutations")
    if draws > 100000:
        raise ValueError("permutations must be <= 100000")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    level = _finite(alpha, "alpha")
    if not 0 < level < 1:
        raise ValueError("alpha must be between 0 and 1")

    candidate_mean = fmean(observed_values)
    control_mean = fmean(control_values)
    observed_difference = candidate_mean - control_mean
    combined = observed_values + control_values
    candidate_size = len(observed_values)
    generator = random.Random(seed)
    extreme = 0
    for _ in range(draws):
        shuffled = list(combined)
        generator.shuffle(shuffled)
        difference = fmean(shuffled[:candidate_size]) - fmean(shuffled[candidate_size:])
        if abs(difference) >= abs(observed_difference) - 1e-15:
            extreme += 1
    p_value = (extreme + 1.0) / (draws + 1.0)
    return {
        "candidate_mean": candidate_mean,
        "control_mean": control_mean,
        "observed_difference": observed_difference,
        "p_value": p_value,
        "alpha": level,
        "permutations": draws,
        "seed": seed,
        "distinguishable": p_value < level,
        "indistinguishable": p_value >= level,
        "control_method": "label_permutation",
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def qualification_gate(
    dsr: Mapping,
    pbo: Mapping,
    *,
    stability: Optional[Mapping] = None,
    regime: Optional[Mapping] = None,
    min_deflated_sharpe: float = 0.95,
    max_pbo: float = 0.50,
) -> dict:
    """Turn statistical diagnostics into one promotion-gate evidence object.

    This is a research gate, not execution authority. It requires a defined
    PBO (not a partial/degenerate CSCV split set), a DSR at or above the
    configured confidence level, a stable local parameter optimum when one is
    supplied, and no under-sampled regime when a regime matrix is supplied.
    The returned object is suitable for a ``multiple_testing`` qualification
    receipt's evidence list.
    """
    dsr_value = _finite(dsr.get("deflated_sharpe"), "dsr.deflated_sharpe")
    confidence = _finite(dsr.get("confidence"), "dsr.confidence")
    threshold = _finite(min_deflated_sharpe, "min_deflated_sharpe")
    pbo_value = pbo.get("pbo")
    reasons = []
    if dsr_value < max(threshold, confidence):
        reasons.append("deflated_sharpe_below_threshold")
    if pbo.get("pbo_defined") is not True or pbo_value is None:
        reasons.append("pbo_undefined")
    else:
        pbo_number = _finite(pbo_value, "pbo.pbo")
        if not 0.0 <= pbo_number <= 1.0:
            raise ValueError("pbo.pbo must be between 0 and 1")
        if pbo_number > _finite(max_pbo, "max_pbo"):
            reasons.append("pbo_above_threshold")
    if stability is not None and stability.get("stable_local_optimum") is not True:
        reasons.append("parameter_neighborhood_unstable")
    if regime is not None and regime.get("under_sampled_regimes"):
        reasons.append("regime_under_sampled")
    return {
        "schema": STATISTICAL_GATE_SCHEMA,
        "passed": not reasons,
        "reasons": reasons,
        "deflated_sharpe": dsr_value,
        "confidence": confidence,
        "pbo": None if pbo_value is None else float(pbo_value),
        "pbo_defined": pbo.get("pbo_defined") is True,
        "stable_local_optimum": (None if stability is None
                                 else stability.get("stable_local_optimum") is True),
        "under_sampled_regimes": ([] if regime is None
                                  else list(regime.get("under_sampled_regimes") or [])),
        "min_deflated_sharpe": threshold,
        "max_pbo": float(max_pbo),
        "execution_authorized": False,
        "production_decision_authorized": False,
    }


def _sequence(values, name: str) -> list:
    if type(values) not in (list, tuple) or not values:
        raise ValueError(f"{name} must be a non-empty list or tuple")
    return list(values)
