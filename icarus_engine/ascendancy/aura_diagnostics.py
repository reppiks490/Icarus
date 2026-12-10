"""Measured descriptive diagnostics over retained development evidence.

Binary Brier/log losses follow Gneiting and Raftery (2007), DOI
10.1198/016214506000001437. Geometric circular block resampling follows
Politis and Romano (1994), DOI 10.1080/01621459.1994.10476870. Resample
quantiles are descriptive; stationarity, dependence and coverage are unverified.
No diagnostic writes an evaluator receipt or grants operational authority.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import math
import random
import struct

from .aura_worker import AUTHORITY, digest, strict_json

EPSILON = 1e-9
MAX_ROWS = 4096


def _number(value, name, low=-1e12, high=1e12, *, integer=False):
    try:
        valid = (not isinstance(value, bool) and isinstance(value, (int, float))
                 and math.isfinite(value) and low <= value <= high)
    except OverflowError:
        valid = False
    if not valid or (integer and type(value) is not int):
        raise ValueError(f"{name} must be a finite bounded {'integer' if integer else 'number'}")
    return value


def _rows(value, *, minimum=1):
    if not isinstance(value, list) or not minimum <= len(value) <= MAX_ROWS:
        raise ValueError("diagnostic input row count is outside its bound")
    return value


def _economic_number(value, name):
    # Replay bounds capital per instrument and fill units, but admits finite
    # prices without a currency cap. Derived equity/profit can exceed 1e12 or
    # cross zero. Native report validation, not a diagnostic cap, admits them.
    return float(_number(value, name, -math.inf, math.inf))


def _unavailable(quantities, names, code, reason):
    for name in names:
        quantities[name] = {"code": code, "reason": reason}


def _calculated(calculate, name, unavailable):
    """Keep an unrepresentable ancillary result distinct from invalid evidence."""
    try:
        value = calculate()
    except OverflowError:
        value = None
    if value is None or not math.isfinite(value):
        _unavailable(unavailable, (name,), "NONFINITE_RESULT",
                     "This quantity is not representable as a finite number for the retained inputs.")
        return None
    return value


def _relative_change(after, before, denominator):
    difference = after - before
    # Opposite-sign finite values can overflow on subtraction even when their
    # capital-relative change is finite. The caller supplies a positive base.
    return difference / denominator if math.isfinite(difference) else after / denominator - before / denominator


def _seal(kind, source, measurements):
    result = {"schema_version": "icarus-aura-diagnostics-v1", "kind": kind,
              "input_sha256": digest(source), "descriptive_only": True,
              "market_performance_qualified": False, **measurements, **AUTHORITY}
    result["diagnostics_sha256"] = digest(result)
    return result


def probability_diagnostics(rows, *, bins=10):
    _rows(rows)
    _number(bins, "bins", 1, 50, integer=True)
    identities, groups, scores = set(), defaultdict(list), []
    buckets = [[] for _ in range(bins)]
    clipped = 0
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"sample_id", "decision_at", "probability", "target"}:
            raise ValueError("probability rows require exact identity, clock, probability and target")
        sid = row["sample_id"]
        if not isinstance(sid, str) or not 1 <= len(sid) <= 128:
            raise ValueError("invalid sample identity")
        if sid in identities:
            raise ValueError("duplicate sample identity")
        identities.add(sid)
        at = _number(row["decision_at"], "decision_at", 0, 253_402_300_799, integer=True)
        p = _number(row["probability"], "probability", 0, 1)
        target = _number(row["target"], "target", 0, 1, integer=True)
        bounded = max(EPSILON, min(1 - EPSILON, p))
        clipped += bounded != p
        item = {"brier": (p - target) ** 2,
                "log_loss": -math.log(bounded if target else 1 - bounded),
                "accuracy": float((p >= .5) == bool(target))}
        scores.append(item)
        groups[at].append(item)
        buckets[min(int(p * bins), bins - 1)].append((p, target))
    def average(items):
        return {key: math.fsum(row[key] for row in items) / len(items) for key in scores[0]}
    reliability = []
    for index, bucket in enumerate(buckets):
        count = len(bucket)
        reliability.append({"lower": index / bins, "upper": (index + 1) / bins,
            "upper_inclusive": index == bins - 1, "count": count,
            "mean_probability": math.fsum(p for p, _ in bucket) / count if count else None,
            "observed_fraction": math.fsum(y for _, y in bucket) / count if count else None})
    ece = math.fsum(row["count"] * abs(row["mean_probability"] - row["observed_fraction"])
                    for row in reliability if row["count"]) / len(rows)
    return _seal("binary_probability", {"rows": rows, "bins": bins}, {
        "row_count": len(rows), "decision_group_count": len(groups), "clipping_epsilon": EPSILON,
        "clipped_probability_count": clipped, "row_weighted": average(scores),
        "decision_group_weighted": average([average(items) for items in groups.values()]),
        "reliability_bins": reliability, "row_weighted_expected_calibration_error": ece,
        "calibration_guarantee_established": False,
        "limitations": ["Reliability bins and ECE depend on the fixed binning and cohort.",
                        "Log loss uses clipped probabilities; boundary values are counted explicitly.",
                        "These retrospective scores do not establish future calibration."]})


def _window(value):
    if not isinstance(value, dict) or set(value) != {"start_at", "end_at"}:
        raise ValueError("window requires exact half-open start/end")
    a = _number(value["start_at"], "window start", 0, 253_402_300_799, integer=True)
    b = _number(value["end_at"], "window end", 0, 253_402_300_799, integer=True)
    if a >= b:
        raise ValueError("window must have positive duration")
    return a, b


def empirical_drift(reference, current, *, reference_window, current_window):
    left, right = _window(reference_window), _window(current_window)
    if left[1] > right[0]:
        raise ValueError("reference/current windows must be disjoint and chronological")
    def values(rows, window):
        _rows(rows, minimum=2)
        result = []
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"at", "value"}:
                raise ValueError("drift row requires exact clock/value")
            at = _number(row["at"], "observation clock", 0, 253_402_300_799, integer=True)
            if not window[0] <= at < window[1]:
                raise ValueError("drift observation is outside its declared window")
            result.append(_number(row["value"], "drift value"))
        return sorted(result)
    a, b = values(reference, left), values(current, right)
    grid, i, j, ks, distance = sorted(set(a + b)), 0, 0, 0.0, 0.0
    for index, x in enumerate(grid):
        while i < len(a) and a[i] <= x:
            i += 1
        while j < len(b) and b[j] <= x:
            j += 1
        difference = abs(i / len(a) - j / len(b))
        ks = max(ks, difference)
        if index + 1 < len(grid):
            distance += difference * (grid[index + 1] - x)
    return _seal("empirical_distribution_drift", {
        "reference": reference, "current": current, "reference_window": reference_window, "current_window": current_window}, {
        "reference_window": reference_window, "current_window": current_window,
        "reference_count": len(a), "current_count": len(b), "ks_distance": ks, "wasserstein_1": distance,
        "mean_change": math.fsum(b) / len(b) - math.fsum(a) / len(a), "p_value": None,
        "limitations": ["Distances describe these two finite windows; no change-point or independence test is claimed.",
                        "Window selection and unmodeled dependence can change interpretation."]})


def equity_diagnostics(points, *, tail_fraction=.05, initial_equity=None):
    _rows(points, minimum=2)
    _number(tail_fraction, "tail_fraction", 1e-9, 1)
    values, previous_at = [], -1
    for point in points:
        if not isinstance(point, dict) or set(point) != {"at", "equity"}:
            raise ValueError("equity points require exact clock/equity")
        at = _number(point["at"], "equity clock", 0, 253_402_300_799, integer=True)
        value = _economic_number(point["equity"], "equity")
        if at <= previous_at:
            raise ValueError("equity clock must be strictly increasing")
        previous_at = at
        values.append(value)
    declared_initial = initial_equity is not None
    initial = (_economic_number(initial_equity, "initial_equity")
               if declared_initial else values[0])
    peak, peaks, unavailable = initial, [], {}
    for value in values:
        peak = max(peak, value)
        peaks.append(peak)
    measurements = {
        "net_change_currency": _calculated(lambda: values[-1] - initial, "net_change_currency", unavailable),
        "maximum_drawdown_currency": _calculated(
            lambda: max(peak - value for peak, value in zip(peaks, values)), "maximum_drawdown_currency", unavailable),
        "net_return": None, "maximum_drawdown_fraction_of_initial_equity": None,
        "maximum_drawdown_fraction_of_running_peak": None,
        "tail_sample_count": None, "empirical_loss_quantile": None, "empirical_upper_tail_mean_loss": None}
    if initial > 0:
        measurements["net_return"] = _calculated(
            lambda: _relative_change(values[-1], initial, initial), "net_return", unavailable)
        for name, denominators in (("maximum_drawdown_fraction_of_initial_equity", [initial] * len(values)),
                                   ("maximum_drawdown_fraction_of_running_peak", peaks)):
            measurements[name] = _calculated(
                lambda: max(_relative_change(peak, value, denominator)
                            for peak, value, denominator in zip(peaks, values, denominators)), name, unavailable)
    else:
        _unavailable(unavailable, ("net_return", "maximum_drawdown_fraction_of_initial_equity"),
                     "NONPOSITIVE_INITIAL_EQUITY", "Capital-relative quantities require a positive initial-equity anchor.")
        _unavailable(unavailable, ("maximum_drawdown_fraction_of_running_peak",),
                     "NONPOSITIVE_RUNNING_PEAK", "The running peak is not positive throughout the anchored path.")
    # A declared capital anchor has no invented market timestamp. It supplies
    # the first mark's denominator and running peak, including entry costs
    # incurred before that mark. Generic point-to-point input keeps its scope.
    before_values = [initial, *values[:-1]] if declared_initial else values[:-1]
    after_values = values if declared_initial else values[1:]
    nonpositive_bases = sum(value <= 0 for value in before_values)
    tail_names = ("tail_sample_count", "empirical_loss_quantile", "empirical_upper_tail_mean_loss")
    if nonpositive_bases:
        # Do not divide by zero, reverse gain/loss signs after negative equity,
        # or discard those increments and describe a selectively shortened tail.
        _unavailable(unavailable, tail_names, "NONPOSITIVE_INCREMENT_BASE",
                     "The full percentage-loss tail requires every preceding equity mark to be positive; no increments were dropped.")
    else:
        losses = [_relative_change(before, after, before) for before, after in zip(before_values, after_values)]
        if not all(math.isfinite(loss) for loss in losses):
            _unavailable(unavailable, tail_names, "NONFINITE_RESULT",
                         "At least one percentage increment is not finite; the full percentage-loss tail is unavailable.")
        else:
            losses.sort(reverse=True)
            tail_count = max(1, math.ceil(len(losses) * tail_fraction))
            measurements.update(tail_sample_count=tail_count, empirical_loss_quantile=losses[tail_count - 1])
            measurements["empirical_upper_tail_mean_loss"] = _calculated(
                lambda: math.fsum(loss / tail_count for loss in losses[:tail_count]),
                "empirical_upper_tail_mean_loss", unavailable)
    return _seal("equity_path", {"points": points, "tail_fraction": tail_fraction, "initial_equity": initial_equity}, {
        "point_count": len(points), **measurements,
        "initial_equity": initial,
        "initial_equity_basis": "declared_before_first_mark" if declared_initial else "first_observed_mark",
        "increment_count": len(before_values), "nonpositive_increment_base_count": nonpositive_bases,
        "nonpositive_equity_point_count": sum(value <= 0 for value in values),
        "tail_fraction": tail_fraction, "availability": "PARTIAL" if unavailable else "AVAILABLE",
        "unavailable_quantities": unavailable,
        "future_tail_guarantee_established": False,
        "limitations": ["Unannualized marked-equity increments, not independent trade outcomes.",
                        "A declared initial-equity anchor precedes the first mark without asserting an extra market timestamp.",
                        "Currency losses and positive-initial-capital fractions remain meaningful through nonpositive equity; loss fractions can exceed one.",
                        "A percentage-loss tail is unavailable if any preceding equity is nonpositive; no partial-cohort tail is substituted.",
                        "The finite upper tail uses ceil(n * tail_fraction); negative losses represent gains.",
                        "This does not estimate unobserved liquidity or extreme market losses."]})


def cost_sensitivity(base_net_profit, fills, scenarios):
    _economic_number(base_net_profit, "base_net_profit")
    _rows(fills)
    if not isinstance(scenarios, list) or not 1 <= len(scenarios) <= 16:
        raise ValueError("one to sixteen declared cost scenarios are required")
    for fill in fills:
        if not isinstance(fill, dict) or set(fill) != {"qty", "tick", "multiplier"}:
            raise ValueError("cost inputs require actual fill units and instrument values")
        for key in fill:
            _number(fill[key], key, 1e-12, 1e9)
    output, names, unavailable = [], set(), {}
    for scenario in scenarios:
        if not isinstance(scenario, dict) or set(scenario) != {"name", "commission_per_unit", "slippage_ticks"}:
            raise ValueError("cost scenario requires exact fields")
        name = scenario["name"]
        if not isinstance(name, str) or not 1 <= len(name) <= 128 or name in names:
            raise ValueError("scenario name must be unique and bounded")
        names.add(name)
        fee = _number(scenario["commission_per_unit"], "additional commission", 0, 1e6)
        slip = _number(scenario["slippage_ticks"], "additional slippage", 0, 1e6)
        extra = math.fsum(fill["qty"] * (fee + slip * fill["tick"] * fill["multiplier"]) for fill in fills)
        net = _calculated(lambda: base_net_profit - extra, name + ".net_profit", unavailable)
        output.append({**scenario, "additional_cost": extra, "net_profit": net})
    return _seal("fixed_fill_cost_sensitivity", {"base_net_profit": base_net_profit, "fills": fills, "scenarios": scenarios}, {
        "base_net_profit": base_net_profit, "fill_count": len(fills), "traded_units": math.fsum(f["qty"] for f in fills),
        "scenarios": output, "fills_reexecuted": False,
        "availability": "PARTIAL" if unavailable else "AVAILABLE", "unavailable_quantities": unavailable,
        "limitations": ["Additional adverse costs are applied to the actual retained fills on both sides.",
                        "Order decisions, fills and quantities are held fixed; liquidity/capacity is unmodeled."]})


def _quantile(values, probability):
    values = sorted(values)
    index = (len(values) - 1) * probability
    lower, upper = math.floor(index), math.ceil(index)
    return values[lower] + (index - lower) * (values[upper] - values[lower])


def stationary_block_summary(values, *, mean_block_length=2, replicates=199, seed=17):
    _rows(values, minimum=2)
    for value in values:
        _number(value, "resampling value")
    _number(mean_block_length, "mean_block_length", 1, len(values))
    _number(replicates, "replicates", 19, 999, integer=True)
    _number(seed, "seed", 0, 2**32 - 1, integer=True)
    rng, means, indices = random.Random(seed), [], hashlib.sha256()
    for _ in range(replicates):
        index, sample = rng.randrange(len(values)), []
        for position in range(len(values)):
            if position:
                index = rng.randrange(len(values)) if rng.random() < 1 / mean_block_length else (index + 1) % len(values)
            indices.update(struct.pack(">I", index))
            sample.append(values[index])
        means.append(math.fsum(sample) / len(sample))
    return _seal("stationary_geometric_block_resampling", {
        "values": values, "mean_block_length": mean_block_length, "replicates": replicates, "seed": seed}, {
        "observed_mean": math.fsum(values) / len(values), "sample_count": len(values),
        "mean_block_length": mean_block_length, "restart_probability": 1 / mean_block_length,
        "replicates": replicates, "seed": seed, "resample_indices_sha256": indices.hexdigest(),
        "resampled_mean_quantiles": {name: _quantile(means, p) for name, p in (("q025", .025), ("q50", .5), ("q975", .975))},
        "coverage_guarantee_established": False,
        "limitations": ["Geometric blocks wrap around the finite observed sequence.",
                        "Stationarity and sufficient weak dependence are not established.",
                        "These are resampled-distribution quantiles, not a qualified confidence interval."]})


def from_fitting_report(report, manifest):
    from .aura_fitting_worker import validate_report
    validate_report(report, manifest)
    artifacts = report["evidence_artifacts"]
    outcomes = {row["outcome_sha256"]: row for row in artifacts["outcome_cohorts"]}
    predictions = {row["prediction_sha256"]: row for row in artifacts["prediction_batches"]}
    probability_rows, gain_rows = {"baseline": [], "augmented": []}, []
    for cohort in artifacts["scoring_cohorts"]:
        if cohort["partition"] != "test":
            continue
        labels = {row["sample_id"]: row["target"] for row in outcomes[cohort["outcome_sha256"]]["rows"]}
        for arm in probability_rows:
            for row in predictions[cohort[arm + "_prediction_sha256"]]["rows"]:
                probability_rows[arm].append({"sample_id": row["sample_id"], "decision_at": row["decision_at"],
                                             "probability": row["probability"], "target": labels[row["sample_id"]]})
        gain_rows.extend({"at": row["decision_at"], "value": row["log_loss_gain"]} for row in cohort["group_scores"])
    gain_rows.sort(key=lambda x: x["at"])
    diagnostics = {arm: probability_diagnostics(rows) for arm, rows in probability_rows.items()}
    if len(gain_rows) >= 2:
        diagnostics["gain_resampling"] = stationary_block_summary([row["value"] for row in gain_rows])
    if len(gain_rows) >= 4:
        split = len(gain_rows) // 2
        diagnostics["gain_drift"] = empirical_drift(gain_rows[:split], gain_rows[split:],
            reference_window={"start_at": gain_rows[0]["at"], "end_at": gain_rows[split]["at"]},
            current_window={"start_at": gain_rows[split]["at"], "end_at": gain_rows[-1]["at"] + 1})
    return _seal("retained_fitting", {"measurement_sha256": digest(report), "run_id": manifest["run_id"]}, diagnostics)


def from_replay_report(report, manifest):
    from .aura_replay_worker import validate_report
    validate_report(report, manifest)
    if report.get("assessment_state") != "measured":
        raise ValueError("replay diagnostics require complete measured evidence")
    bundle = strict_json(report["diagnostics"]["frozen_inputs"]["artifact_json"]["replay_bundle"])
    instruments = {row["symbol"]: row for row in bundle["instruments"]}
    results = report["diagnostics"]["native_results"]
    diagnostics = {}
    for role in ("baseline", "candidate"):
        curves, fills = defaultdict(list), []
        for result in results:
            if result["role"] != role:
                continue
            instrument = instruments[result["symbol"]]
            for point in result["native_replay"]["equity_path"]:
                if point["chart_open_at"] >= bundle["protocol"]["window_start"]:
                    curves[point["chart_open_at"]].append(point["equity"])
            fills.extend({"qty": fill["qty"], "tick": instrument["tick"], "multiplier": instrument["multiplier"]}
                         for fill in result["native_replay"]["fills"])
        points = [{"at": at, "equity": math.fsum(values)} for at, values in sorted(curves.items())]
        capital = bundle["protocol"]["capital_per_instrument"] * len(bundle["protocol"]["universe"])
        diagnostics[role] = {"risk": equity_diagnostics(points, initial_equity=capital)}
        if fills:
            diagnostics[role]["cost_sensitivity"] = cost_sensitivity(report["metrics"][role + "_net_profit"], fills, [
                {"name": "one_extra_tick", "commission_per_unit": 0, "slippage_ticks": 1},
                {"name": "one_extra_tick_plus_unit_fee", "commission_per_unit": 1, "slippage_ticks": 1}])
    availability = "PARTIAL" if any(part["availability"] == "PARTIAL"
        for role in diagnostics.values() for part in role.values()) else "AVAILABLE"
    return _seal("retained_native_replay", {"measurement_sha256": digest(report), "run_id": manifest["run_id"]},
                 {"availability": availability, **diagnostics})
