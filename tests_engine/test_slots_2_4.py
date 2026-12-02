# Claude (Opus 5.5) — 2026-09-27. SPEC.md slots 2-4. Slot 2 ranks candidates from their earlier strict-lead
# pairs only; slots 3 and 4 have data gates but no model in the spec, so they never invent one.
import json
import random

from icarus_engine.trainers.ledger import claim_holdout

T0 = 1_700_000_000
EMPTY = []


def _bars(closes, step=60, **cols):
    out = []
    for i, c in enumerate(closes):
        o = closes[i - 1] if i else c
        out.append({"ts": T0 + i * step, "open": o, "high": max(o, c) + 0.1, "low": min(o, c) - 0.1,
                    "close": c, "tide_long": 0.0, "tide_short": 0.0, **cols})
    return out


def _market(n=1200, seed=4):
    rng = random.Random(seed)
    moves = [rng.choice((1.0, -1.0)) for _ in range(n)]
    lead, ex = [100.0], [100.0, 100.0]
    for m in moves[1:]:
        lead.append(lead[-1] + m)      # the leader's bar k moves by m ...
        ex.append(ex[-1] + m)          # ... and the execution bar k+1 follows
    noise = [100.0]
    for _ in moves[1:]:
        noise.append(noise[-1] + rng.choice((1.0, -1.0)))
    return _bars(ex), {"LEAD": _bars(lead), "NOISE": _bars(noise)}


def _rated_market(n=1500, seed=4, rates=(0.7, 0.3)):
    """Candidates that agree with the next execution move at a fixed rate each: stable, but noisy over 20 pairs."""
    rng = random.Random(seed)
    moves = [rng.choice((1.0, -1.0)) for _ in range(n)]
    ex = [100.0, 100.0]
    for m in moves[1:]:
        ex.append(ex[-1] + m)
    cands = {}
    for j, rate in enumerate(rates):
        c = [100.0]
        for m in moves[1:]:
            c.append(c[-1] + (m if rng.random() < rate else -m))
        cands[f"C{j}"] = _bars(c)
    return _bars(ex), cands


# ---- slot 2: rows ----
# The synthetic markets are exact 1-minute clock bars, so they declare floored=False.-------------------------------------------------------------------------------

def test_rank_target_is_agreement_with_the_next_execution_move():
    from icarus_engine.trainers.rank_slot import rank_rows
    ex, cands = _market(300)
    rows = rank_rows(ex, {"LEAD": cands["LEAD"]}, EMPTY, floored=False)
    assert len(rows) > 250 and all(r["y"] == 1 for r in rows)


def test_rank_inputs_start_from_a_neutral_prior():
    from icarus_engine.trainers.rank_slot import RANK_KEYS, rank_rows
    ex, cands = _market(300)
    first = rank_rows(ex, {"LEAD": cands["LEAD"]}, EMPTY, floored=False)[0]
    assert list(first["x"]) == list(RANK_KEYS)
    assert first["x"] == {"sign_agree": 0.5, "tide_agree": 0.5, "macro_agree": 0.5, "overlap": 0.0}


def test_a_rows_own_outcome_never_enters_its_inputs():
    from icarus_engine.trainers.rank_slot import rank_rows
    ex, cands = _market(300)
    base = rank_rows(ex, {"NOISE": cands["NOISE"]}, EMPTY, floored=False)
    j = 120
    at = next(i for i, b in enumerate(ex) if b["ts"] == base[j]["label_ts"])
    flipped = [dict(b) for b in ex]
    delta = 2 * (flipped[at - 1]["close"] - flipped[at]["close"])
    for b in flipped[at:]:
        b["close"] += delta                   # reverses execution move `at`, keeps every other move
    moved = rank_rows(flipped, {"NOISE": cands["NOISE"]}, EMPTY, floored=False)
    assert moved[j]["y"] == -base[j]["y"]
    assert moved[j]["x"] == base[j]["x"]
    assert all(moved[i] == base[i] for i in range(j))


def test_pooled_rows_are_time_ordered_and_purged_at_slice_edges():
    from icarus_engine.trainers.dataset import purged_slices
    from icarus_engine.trainers.rank_slot import rank_rows
    ex, cands = _market()
    rows = rank_rows(ex, cands, EMPTY, floored=False)
    assert [r["ts"] for r in rows] == sorted(r["ts"] for r in rows)
    train, valid, hold = purged_slices(rows)
    assert max(r["label_ts"] for r in train) < valid[0]["ts"]
    assert max(r["label_ts"] for r in valid) < hold[0]["ts"]
    assert max(r["ts"] for r in train) < valid[0]["ts"] and max(r["ts"] for r in valid) < hold[0]["ts"]
    # The label's true availability, not just its decision timestamp, must clear the
    # next slice. Otherwise the last pre-boundary row trains on a bar that closes
    # inside the validation/holdout slice (TIM-03).
    assert max(r["label_available_ts"] for r in train) < valid[0]["ts"]
    assert max(r["label_available_ts"] for r in valid) < hold[0]["ts"]


def test_ranker_significance_respects_overlapping_input_windows(tmp_path):
    from icarus_engine.trainers.rank_slot import WINDOW, rank_rows
    ex, cands = _rated_market(n=3000, rates=(0.75, 0.25))
    rows = rank_rows(ex, cands, EMPTY, floored=False)
    report, _ = _train(tmp_path, rows)
    sig = report["significance"]
    assert sig["minimum_lag"] == WINDOW - 1
    assert sig["vs_naive"]["lag"] >= WINDOW - 1
    assert sig["vs_null"]["lag"] >= WINDOW - 1
    # Two candidates share each decision timestamp: the test must see decisions,
    # not rows, so duplicate same-decision rows cannot masquerade as sample size.
    from icarus_engine.trainers.dataset import purged_slices
    hold = purged_slices(rows)[2]
    assert sig["rows"] == report["n_hold"]
    assert sig["clusters"] == len({r["ts"] for r in hold}) < sig["rows"]


def test_newey_west_minimum_lag_widens_dependent_standard_error():
    from icarus_engine.trainers.metrics import paired_test
    # Persistent 25-row regimes create positive autocovariance in the per-row
    # loss differences; an iid standard error is too small.
    d = ([-0.04] * 25 + [0.02] * 25) * 8
    naive = paired_test(d)
    dependent = paired_test(d, minimum_lag=19)
    assert dependent["lag"] == 19
    assert dependent["se"] > naive["se"]


def test_pooled_significance_collapses_rows_from_the_same_decision():
    import math
    from icarus_engine.trainers.metrics import significance

    # 25 candidates at each of 200 decisions. Every row inside a decision is the
    # same observation, and the edge alternates in 20-decision blocks. A per-row
    # test sees 5000 independent rows and calls this significant; a decision-level
    # test sees 200 persistent blocks and does not.
    decisions = [t for t in range(200) for _ in range(25)]
    ys = [1] * len(decisions)
    ps = [math.exp(-(math.log(2.0) + (-0.03 if (t // 20) % 2 == 0 else 0.02)))
          for t in decisions]
    base = [0.5] * len(ps)
    naive = significance(ps, base, 0.5, ys, "base", minimum_lag=19)
    clustered = significance(ps, base, 0.5, ys, "base", minimum_lag=19,
                             clusters=decisions)
    assert naive["significant"] is True
    assert clustered["significant"] is False
    assert clustered["rows"] == 5000 and clustered["clusters"] == 200
    assert clustered["vs_base"]["n"] == 200


def test_pooled_significance_preserves_the_row_weighted_mean_with_unequal_decisions():
    import math
    from icarus_engine.trainers.metrics import significance

    # Decisions alternate one row and 25 rows. The singleton edge is +0.03 and the
    # crowded edge is -0.01, so the row-weighted mean is negative while the mean of
    # decision means is positive. Significance must describe the reported row mean.
    decisions, diffs = [], []
    for t in range(100):
        size = 1 if t % 2 == 0 else 25
        for j in range(size):
            decisions.append(t)
            diffs.append((0.03 if size == 1 else -0.01) + (0.0001 * j if size > 1 else 0.0))
    ys = [1] * len(diffs)
    ps = [math.exp(-(math.log(2.0) + d)) for d in diffs]
    base = [0.5] * len(ps)
    row_mean = sum(diffs) / len(diffs)
    clustered = significance(ps, base, 0.5, ys, "base", minimum_lag=19, clusters=decisions)
    assert clustered["rows"] == len(diffs) and clustered["clusters"] == 100
    assert abs(clustered["vs_base"]["mean"] - row_mean) < 1e-12
    assert clustered["vs_base"]["n"] == 100


def test_a_single_decision_cannot_be_significant():
    from icarus_engine.trainers.metrics import significance
    report = significance([0.9], [0.5], 0.5, [1], "base", clusters=[7])
    assert report["clusters"] == 1
    assert report["significant"] is False
    assert report["vs_base"]["p"] == 1.0


def test_constant_loss_differences_are_not_certainty():
    import math
    from icarus_engine.trainers.metrics import paired_test, significance
    assert paired_test([-0.1] * 10)["p"] == 1.0
    ps = [math.exp(-(math.log(2.0) - 0.02))] * 10
    report = significance(ps, [0.5] * 10, 0.5, [1] * 10, "base",
                          clusters=list(range(10)))
    assert report["rows"] == 10 and report["clusters"] == 10
    assert report["vs_base"]["se"] == 0.0
    assert report["significant"] is False and report["vs_base"]["p"] == 1.0


# ---- slot 2: training, ledger, replay ---------------------------------------------------------------

def _train(tmp_path, rows):
    from icarus_engine.trainers import rank_slot
    out = tmp_path / "NQ_clock_minutes_rank.json"
    return rank_slot.train(rows, "NQ", "clock_minutes", out_path=out, ledger_path=tmp_path / "l.sqlite3"), out


def test_ranker_beats_both_baselines_on_stable_but_noisy_candidates(tmp_path):
    from icarus_engine.trainers.rank_slot import RANK_KEYS, rank_rows
    ex, cands = _rated_market()
    r, out = _train(tmp_path, rank_rows(ex, cands, EMPTY, floored=False))
    assert r["status"] == "fitted" and r["slot"] == "rank" and r["features"] == list(RANK_KEYS)
    assert r["holdout_logloss"] < r["baseline"]["null_logloss"]
    assert r["holdout_logloss"] < r["baseline"]["naive_logloss"]
    assert r["incremental_value_status"] == "PASS" and r["holdout_claim"]["status"] == "NEW"
    assert r["execution_authorized"] is False and json.loads(out.read_text()) == r


def test_gate_refuses_a_ranker_that_the_naive_trailing_rate_beats(tmp_path):
    from icarus_engine.trainers.qualify import qualify_rank
    from icarus_engine.trainers.rank_slot import rank_rows
    ex, cands = _market()                      # a perfect leader: the raw trailing rate is already near-optimal
    rows = rank_rows(ex, cands, EMPTY, floored=False)
    r, out = _train(tmp_path, rows)
    assert r["holdout_logloss"] < r["baseline"]["null_logloss"]
    assert r["holdout_logloss"] >= r["baseline"]["naive_logloss"] and r["incremental_value_status"] == "FAIL"
    assert qualify_rank(out, "NQ", "clock_minutes", rows, ledger_path=tmp_path / "l.sqlite3")[0] == "BLOCKED_BASELINE_NOT_BEATEN"


def test_rank_and_xgb_claims_live_in_separate_slots(tmp_path):
    db = tmp_path / "l.sqlite3"
    assert claim_holdout(db, "NQ", "clock_minutes", 1, 2, "r1", "s1", 5,
                         study_start=1, observed_end=2) == "NEW"
    assert claim_holdout(db, "NQ", "clock_minutes", 1, 2, "r2", "s2", 5, slot="rank",
                         study_start=1, observed_end=2) == "NEW"
    assert claim_holdout(db, "NQ", "clock_minutes", 1, 2, "r3", "s3", 5, slot="rank",
                         study_start=1, observed_end=2) == "BLOCKED_HOLDOUT_REUSE"


def test_later_study_cannot_train_through_an_earlier_outcome_window(tmp_path):
    db = tmp_path / "l.sqlite3"
    # The first study trains from 0, holds out 100..200, and its labels remain
    # observable through 260. A disjoint later holdout is still contaminated if
    # its training span reaches that outcome window.
    assert claim_holdout(db, "NQ", "clock_minutes", 100, 200, "r1", "s1", 10,
                         study_start=0, observed_end=260) == "NEW"
    assert claim_holdout(db, "NQ", "clock_minutes", 300, 400, "r2", "s2", 10,
                         study_start=200, observed_end=400) == "BLOCKED_HOLDOUT_REUSE"
    assert claim_holdout(db, "NQ", "clock_minutes", 300, 400, "r2", "s2", 10,
                         study_start=261, observed_end=400) == "NEW"


def test_label_horizon_fails_closed_on_a_missing_terminal_witness():
    from icarus_engine.trainers.ledger import label_horizon
    assert label_horizon([{"label_available_ts": 10}, {"label_available_ts": 12}]) == 12
    assert label_horizon([{"label_available_ts": 10}, {"label_available_ts": None}]) is None
    assert label_horizon([{"label_available_ts": 10}, {"label_available_ts": True}]) is None


def test_unknown_or_legacy_horizon_blocks_a_later_study(tmp_path):
    import sqlite3
    db = tmp_path / "l.sqlite3"
    # A legacy row has no outcome bound. The later study cannot prove it is clean,
    # even though its own holdout is strictly disjoint.
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE holdout (slot TEXT, symbol TEXT, family TEXT, hold_start REAL, "
                "hold_end REAL, rows_sha256 TEXT, study_sha256 TEXT, n_hold INTEGER, first_seen_utc TEXT)")
    con.execute("INSERT INTO holdout VALUES ('xgb','NQ','clock_minutes',100,200,'r1','s1',10,'2026-01-01T00:00:00Z')")
    con.commit(); con.close()
    assert claim_holdout(db, "NQ", "clock_minutes", 300, 400, "r2", "s2", 10,
                         study_start=201, observed_end=400) == "BLOCKED_HOLDOUT_REUSE"


def test_replay_cannot_keep_a_narrower_horizon(tmp_path):
    db = tmp_path / "l.sqlite3"
    assert claim_holdout(db, "NQ", "clock_minutes", 100, 200, "r1", "s1", 10,
                         study_start=0, observed_end=200) == "NEW"
    assert claim_holdout(db, "NQ", "clock_minutes", 100, 200, "r1", "s1", 10,
                         study_start=0, observed_end=260) == "REPLAY"
    assert claim_holdout(db, "NQ", "clock_minutes", 300, 400, "r2", "s2", 10,
                         study_start=201, observed_end=400) == "BLOCKED_HOLDOUT_REUSE"


def test_a_point_estimate_win_without_significance_does_not_qualify(tmp_path):
    from icarus_engine.trainers.qualify import qualify_rank
    from icarus_engine.trainers.rank_slot import rank_rows
    ex, cands = _rated_market()                  # beats the naive rate on the point estimate only (p ~ 0.10)
    rows = rank_rows(ex, cands, EMPTY, floored=False)
    r, out = _train(tmp_path, rows)
    assert r["incremental_value_status"] == "PASS" and r["significance"]["significant"] is False
    assert qualify_rank(out, "NQ", "clock_minutes", rows, ledger_path=tmp_path / "l.sqlite3")[0] ==         "BLOCKED_BASELINE_NOT_BEATEN"


def test_rank_artifact_replays_from_the_rows(tmp_path):
    from icarus_engine.trainers.qualify import qualify_rank
    from icarus_engine.trainers.rank_slot import rank_rows
    ex, cands = _rated_market(n=3000, rates=(0.75, 0.25))    # enough data for the gain to be significant
    rows = rank_rows(ex, cands, EMPTY, floored=False)
    r, out = _train(tmp_path, rows)
    assert r["significance"]["significant"] is True
    assert qualify_rank(out, "NQ", "clock_minutes", rows, ledger_path=tmp_path / "l.sqlite3")[0] == "VALID_RANKER"
    assert qualify_rank(out, "NQ", "clock_minutes", None, ledger_path=tmp_path / "l.sqlite3")[0] == "UNKNOWN"
    assert qualify_rank(out, "ES", "clock_minutes", rows, ledger_path=tmp_path / "l.sqlite3")[0] == "BLOCKED_IDENTITY_MISMATCH"
    assert qualify_rank(out, "NQ", "clock_minutes", rows[:-5], ledger_path=tmp_path / "l.sqlite3")[0] == "BLOCKED_IDENTITY_MISMATCH"
    d = json.loads(out.read_text())
    out.write_text(json.dumps(dict(d, window=5)))
    assert qualify_rank(out, "NQ", "clock_minutes", rows, ledger_path=tmp_path / "l.sqlite3")[0] == "BLOCKED_IDENTITY_MISMATCH"
    out.write_text(json.dumps(d))
    out.write_text(json.dumps(dict(d, holdout_logloss=d["holdout_logloss"] * 0.9)))
    assert qualify_rank(out, "NQ", "clock_minutes", rows, ledger_path=tmp_path / "l.sqlite3")[0] == "BLOCKED_PROVENANCE"
    out.write_text(json.dumps(dict(d, execution_authorized=True)))
    assert qualify_rank(out, "NQ", "clock_minutes", rows, ledger_path=tmp_path / "l.sqlite3")[0] == "BLOCKED_EXECUTION_AUTHORITY"
    out.write_text(json.dumps(dict(d, n_hold=d["n_hold"] + 1)))
    assert qualify_rank(out, "NQ", "clock_minutes", rows, ledger_path=tmp_path / "l.sqlite3")[0] == "BLOCKED_PROVENANCE"
    forged = dict(d)
    forged["holdout_claim"] = dict(d["holdout_claim"],
                                    observed_end_ts=d["holdout_claim"]["hold_end_ts"])
    out.write_text(json.dumps(forged))
    assert qualify_rank(out, "NQ", "clock_minutes", rows, ledger_path=tmp_path / "l.sqlite3")[0] == "BLOCKED_TEMPORAL_INTEGRITY"


def test_rank_cli_trains_from_files(tmp_path):
    from icarus_engine.trainers.__main__ import main
    ex, cands = _market(700)
    def write(name, bars):
        p = tmp_path / f"{name}.csv"
        p.write_text("time,open,high,low,close\n" + "\n".join(
            f"{b['ts']},{b['open']},{b['high']},{b['low']},{b['close']}" for b in bars) + "\n")
        return p
    out = tmp_path / "NQ_clock_minutes_rank.json"
    rc = main(["--slot", "rank", "--path", str(write("NQ", ex)), "--chart-type", "minutes", "--asset", "NQ",
               "--cand", f"LEAD={write('LEAD', cands['LEAD'])}", "--cand", f"NOISE={write('NOISE', cands['NOISE'])}",
               "--out", str(out), "--ledger", str(tmp_path / "l.sqlite3")])
    r = json.loads(out.read_text())
    assert rc == 0 and r["candidates"] == ["LEAD", "NOISE"] and r["execution_authorized"] is False


# ---- slots 3 and 4: gates only -----------------------------------------------------------------------

def _csv(tmp_path, header, n=50):
    p = tmp_path / "x.csv"
    cols = header.split(",")
    p.write_text(header + "\n" + "\n".join(",".join(str(T0 + i) if c == "time" else "1" for c in cols)
                                          for i in range(n)) + "\n")
    return p


def test_regime_skips_without_a_vol_or_rate_series(tmp_path):
    from icarus_engine.trainers.regime_slot import train
    r = train(_csv(tmp_path, "time,open,high,low,close,Volume"), "NQ")
    assert r["status"] == "skipped" and r["slot"] == "regime" and r["execution_authorized"] is False


def test_regime_with_a_series_waits_for_the_owner_to_define_the_model(tmp_path):
    from icarus_engine.trainers.regime_slot import train
    r = train(_csv(tmp_path, "time,open,high,low,close,RATE"), "NQ")
    assert r["status"] == "blocked" and r["series"] == ["RATE"] and "owner" in r["reason"]
    assert r["execution_authorized"] is False


def test_fail_slot_needs_thirty_losers_then_waits_for_the_owner(tmp_path):
    from icarus_engine.trainers.fail_slot import train
    def journal(n):
        p = tmp_path / f"j{n}.csv"
        p.write_text("symbol,pnl,exit_ts,side\n" + "\n".join(f"NQ,-1,{T0 + i},long" for i in range(n)) + "\n")
        return p
    few = train(journal(29), "NQ")
    many = train(journal(30), "NQ")
    assert few["status"] == "skipped" and few["n_losers"] == 29 and few["execution_authorized"] is False
    assert many["status"] == "blocked" and "owner" in many["reason"] and many["execution_authorized"] is False
