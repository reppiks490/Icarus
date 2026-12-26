#!/usr/bin/env python3
"""ASCENDANCY intake Convention v2 tooling (2026-12-24). Stdlib only.

Implements CONVENTION-V2.md (sibling of tools/): controlled-vocabulary
structured fingerprint (rfp-v2), validator v2, whole-batch preflight using
Foundry's own normalize_candidate() from the pinned vendored copy
(vendor/foundry.py, see vendor/PIN.json), and a registration loader with
idempotency key = foundry_candidate_id and defined partial-failure resume.
Self-contained: run preflight/tests from the directory containing tools/
and vendor/ (see CONVENTION-V2.md and the batch README).

Identity spellings are frozen: file_digest, foundry_candidate_id,
research_fingerprint ("rfp-v2:<sha256>" for new bodies; legacy "rfp-v1:..."
is read-only history, never minted again).

This module never grants authority. Registration earns at most
READY_FOR_PROTECTED_QUALIFICATION downstream, never execution authority.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "vendor"))
import foundry as _foundry  # pinned vendored copy, vendor/PIN.json

SCHEMA_VERSION = _foundry.SCHEMA_VERSION  # icarus-ascendancy-candidate-v1
CANDIDATE_BODY_VERSION = "candidate-body-v1"
CONVENTION_VERSION = "ascendancy-intake-convention-v2"
MANIFEST_SCHEMA = "ascendancy-intake-manifest-v2"
RFP_VERSION = "rfp-v2"
# Pinned intake commit: reppiks490/Icarus HEAD at 2026-12-24 fetch.
# Body source_commit for NEW candidates must equal this (see CONVENTION-V2 §4:
# it is a pin, NOT provenance). Update only by convention amendment + manifest pin.
PINNED_INTAKE_COMMIT = "53fae4c8ba7e33c3a251473c610bb6a93617db69"
FOUNDRY_SOURCE_COMMIT = PINNED_INTAKE_COMMIT
FOUNDRY_SOURCE_REPO = "reppiks490/Icarus"
# Git blob SHA of the vendored foundry.py at FOUNDRY_SOURCE_COMMIT
# (vendor/PIN.json). Header must pin this exact value, not any 40-hex.
FOUNDRY_SOURCE_BLOB_SHA = "5db685aba37270376be116480d9ea8cbe0df30b8"
FAMILY_ID = "ascendancy-intake-programme-v1"  # one programme family (B3)
# Mechanism-level holdout stamp (B3/F3): inside mechanism so Foundry hashes
# it and a registered record cannot be mistaken for holdout-protected.
# "pinned" may only be claimed in a superseding body once a holdout dataset
# is actually pinned; until then every new body stamps undeclared.
HOLDOUT_STATUS_UNDECLARED = "undeclared_not_evaluable"
HOLDOUT_STATUSES = {HOLDOUT_STATUS_UNDECLARED, "pinned"}
# Title-similarity adjudication trigger (B1/F2): title-token Jaccard at or
# above the condense pass's title threshold (0.40) flags a pair for recorded
# adjudication in preflight, in-batch (both entries) and vs existing entries.
TITLE_SIMILARITY_THRESHOLD = 0.40
_TITLE_STOPWORDS = {"a", "an", "the", "of", "in", "on", "for", "with",
                    "and", "or", "to", "vs"}

# --- Controlled vocabulary (rfp-v2 structured core). No free text. ---
# Adding a value is a convention amendment (bump vocab version in manifest
# header); ingesters may not invent values. "unclassified_declared" is the
# honest escape hatch: valid, warned, and forces adjudication review.
VOCAB_VERSION = "structured-core-vocab-v1"
VOCAB = {
    "signal_operator": {
        "cross_sectional_rank_sort", "time_series_sign", "threshold_cross",
        "breakout_level", "mean_reversion_zscore", "calendar_window",
        "event_window", "pairs_spread", "options_structure",
        "volatility_scaling", "carry_yield_rank", "fundamental_ratio_rank",
        "text_ml_score", "network_link_sort", "auction_imbalance",
        "order_flow_imbalance", "term_structure_slope", "beta_exposure_sort",
        "liquidity_state_condition", "pattern_geometry",
        "unclassified_declared",
    },
    "universe": {
        "us_equities_broad", "us_large_cap_equities", "us_equity_index",
        "global_equities", "country_indices", "futures_diversified",
        "commodity_futures", "fx_pairs", "rates_treasuries",
        "corporate_bonds", "equity_options_single_name", "index_options",
        "crypto_assets", "etf_basket", "pairs_universe", "multi_asset",
        "unclassified_declared",
    },
    "formation": {
        "intraday_minutes", "daily_1_5", "weekly_1_4", "monthly_1",
        "monthly_3_6", "monthly_12", "annual", "event_relative",
        "calendar_fixed", "state_conditional", "none_spot",
        "unclassified_declared",
    },
    "holding": {
        "intraday_same_day", "days_1_5", "weeks_1_4", "monthly_1",
        "monthly_3_6", "monthly_12_plus", "event_window",
        "until_signal_flip", "calendar_window", "unclassified_declared",
    },
    "weighting": {
        "equal", "value", "inverse_volatility", "beta_scaled",
        "rank_weighted", "volatility_target", "fixed_notional",
        "delta_hedged", "vega_neutral", "dv01_matched", "full_flat_binary",
        "scaled_exposure", "unclassified_declared",
    },
    "direction": {
        "long_short", "long_only", "long_flat", "short_only",
        "market_neutral_long_short", "timing_long_flat", "spread_long_short",
        "unclassified_declared",
    },
    "market": {
        "equities", "equity_index", "futures", "fx", "rates", "credit",
        "options", "crypto", "commodities", "multi_asset",
        "unclassified_declared",
    },
    "timeframe": {
        "intraday", "daily", "weekly", "monthly", "quarterly", "annual",
        "event_driven", "unclassified_declared",
    },
}
STRUCTURED_CORE_FIELDS = tuple(VOCAB.keys())

# Volatile metadata: hashed verbatim by Foundry, so it must never enter a NEW
# candidate body. It belongs in the manifest sidecar (CONVENTION-V2 §3).
VOLATILE_METADATA_KEYS = {
    "retrieved_at", "lane", "batch", "batch_id", "ingested_by",
    "pepe_overlap_check", "overlap_check", "overlap_notes", "notes",
}
FORBIDDEN_BODY_KEYS = {
    "batch", "batch_id", "lane", "file", "path", "slug", "file_digest",
    "foundry_candidate_id", "candidate_id", "research_fingerprint",
}
# Deterministic strike-selection phrasing is not an unchosen parameter.
_AMBIGUOUS_OK = ("at_or_above", "at_or_below")
LICENSED_PIT_KW = re.compile(
    r"point_in_time|pit_|ibes|crsp|compustat|optionmetrics|consensus|"
    r"customer_disclosure|supplier_link|borrow|delisting|constituent|"
    r"index_membership|characteristic_data|analyst_estimate|13f|holdings_panel",
    re.I)
_EXEC_RE = re.compile(
    r"^(executable_now|needs_operator:[a-z0-9_]+|"
    r"needs_precomputed_panel:[a-z0-9_]+)$")


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)


def _sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def file_digest(raw_bytes):
    return hashlib.sha256(raw_bytes).hexdigest()


def normalize_candidate(body):
    """Foundry's own normalize_candidate() (pinned vendored copy)."""
    return _foundry.normalize_candidate(body)


def foundry_candidate_id(body):
    return normalize_candidate(body)["candidate_id"]


def structured_core(body):
    mech = body.get("mechanism", {}) if isinstance(body, dict) else {}
    core = mech.get("structured_core")
    return core if isinstance(core, dict) else None


def research_fingerprint_v2(body):
    """rfp-v2: sha256 of canonical controlled-vocabulary structured core.

    A collision is a flag requiring adjudication, not a duplicate verdict:
    coarse formation/holding buckets mean parameter neighbours collide by
    design, and distinct mechanisms can share a core.
    """
    core = structured_core(body)
    if core is None:
        raise ValueError("mechanism.structured_core missing (required for rfp-v2)")
    payload = {"version": RFP_VERSION, "vocab_version": VOCAB_VERSION,
               **{k: core.get(k) for k in STRUCTURED_CORE_FIELDS}}
    return f"{RFP_VERSION}:{_sha256_text(_canonical(payload))}"


def research_fingerprint_v1_legacy(body):
    """Legacy rfp-v1 (free-text core). Read-only history; never mint new."""
    mech = body.get("mechanism", {}) if isinstance(body, dict) else {}
    core = {k: mech.get(k) for k in
            ("family", "market", "timeframe", "direction", "entry_rule_type",
             "exit_rule_type", "key_parameters_bucketed")}
    canon = json.dumps(core, sort_keys=True, separators=(",", ":"), default=str)
    return f"rfp-v1:{hashlib.sha256(canon.encode()).hexdigest()}"


def contract_identity_hash(body, holdout_id=None, cost_model_ref=None):
    """Contract identity v2: objectives + holdout + cost model ONLY.

    descriptor_keys are excluded by design (B3): cosmetic descriptor edits
    must not mint a fresh holdout identity. Until a holdout dataset is
    pinned, holdout_id is the literal "undeclared" and the record is
    not-evaluable.
    """
    contract = body.get("evaluation_contract", {}) if isinstance(body, dict) else {}
    objectives = sorted(
        ({"name": o.get("name"), "direction": str(o.get("direction", "")).lower()}
         for o in contract.get("objectives", []) if isinstance(o, dict)),
        key=lambda r: r["name"] or "")
    payload = {
        "version": "contract-identity-v2",
        "objectives": objectives,
        "protected_holdout_required": contract.get("protected_holdout_required") is True,
        "holdout_id": holdout_id or "undeclared",
        "cost_model_ref": cost_model_ref or "undeclared",
    }
    return _sha256_text(_canonical(payload))


def data_status(body):
    """needs_evidence if any required observation is unavailable/needs_evidence."""
    for obs in body.get("required_observations", []) or []:
        if isinstance(obs, dict) and obs.get("evidence_class") in (
                "unavailable", "needs_evidence"):
            return "needs_evidence"
    return "evidence_claimed"


def executability_status(body):
    mech = body.get("mechanism", {}) if isinstance(body, dict) else {}
    return mech.get("executability_status")


def holdout_status(body):
    mech = body.get("mechanism", {}) if isinstance(body, dict) else {}
    return mech.get("holdout_status")


def unclassified_fields(body):
    core = structured_core(body) or {}
    return [f for f in STRUCTURED_CORE_FIELDS
            if core.get(f) == "unclassified_declared"]


def title_tokens(title):
    return {w for w in re.findall(r"[a-z0-9]+", str(title or "").lower())
            if w not in _TITLE_STOPWORDS and len(w) > 1}


def title_similarity(title_a, title_b):
    """Title-token Jaccard; 0.0 when either title has no usable tokens."""
    a, b = title_tokens(title_a), title_tokens(title_b)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def evaluable(body, holdout_id=None):
    """Evaluation gate: executable + evidence + pinned holdout. All three.
    A body stamped undeclared_not_evaluable is never evaluable, even if a
    manifest later pins a holdout: pinning requires a superseding body
    (counted as a trial), so the stamp can never silently upgrade."""
    return (executability_status(body) == "executable_now"
            and data_status(body) == "evidence_claimed"
            and holdout_status(body) == "pinned"
            and bool(holdout_id))


def validate_v2(body, mode="new", pinned_commit=PINNED_INTAKE_COMMIT):
    """Validator v2. Returns {errors, warnings, data_status,
    executability_status, evaluable_without_holdout_pin}.

    mode="new": Convention v2 rules are errors.
    mode="legacy": pre-v2 bodies; v2-only rules downgrade to warnings so the
    existing 722 can be audited without pretending they comply.
    Honest unavailable/needs_evidence is NEVER an error in either mode (B4):
    it is a valid registrable state that blocks evaluation.
    """
    errors, warnings = [], []
    def v2(msg):  # error for new, warning for legacy
        (errors if mode == "new" else warnings).append(msg)

    if not isinstance(body, dict):
        return {"errors": ["candidate must be an object"], "warnings": [],
                "data_status": "needs_evidence", "executability_status": None,
                "evaluable_without_holdout_pin": False}
    mech = body.get("mechanism", {}) if isinstance(body.get("mechanism"), dict) else {}
    meta = body.get("metadata", {}) if isinstance(body.get("metadata"), dict) else {}

    bad_keys = FORBIDDEN_BODY_KEYS & set(body)
    if bad_keys:
        errors.append(f"batch/path/identity metadata inside candidate body: "
                      f"{sorted(bad_keys)} (Foundry silently drops unknown "
                      f"top-level fields; they are not identity)")
    for key in ("execution_authorized", "production_decision_authorized",
                "broker_authority"):
        if body.get(key) not in (None, False):
            errors.append(f"{key} must be absent or false (authority escalation)")
    if "executability_status" in body and "executability_status" not in mech:
        warnings.append("top-level executability_status is dropped by Foundry "
                        "normalize_candidate; put it in mechanism.* so it is hashed")

    # source_commit semantics (B2): pin, not provenance.
    if body.get("source_commit") != pinned_commit:
        v2(f"source_commit {body.get('source_commit')!r} != pinned intake "
           f"commit {pinned_commit} (new bodies pin it; it is not provenance)")

    # Volatile metadata trap (Legion Change 2 / B2).
    volatile = VOLATILE_METADATA_KEYS & set(meta)
    if volatile:
        v2(f"volatile metadata in body {sorted(volatile)}: metadata is hashed "
           f"verbatim by Foundry, so this mints a new candidate_id on "
           f"re-ingest; move to manifest sidecar")
    if body.get("origin") == "public_research":
        if not meta.get("source_url"):
            errors.append("metadata.source_url required for public_research "
                          "(true provenance, with author/source_title)")
        if not meta.get("source_verified_against"):
            warnings.append("metadata.source_verified_against missing "
                            "(full_text|abstract) — N2 source hygiene")
        elif meta["source_verified_against"] not in ("full_text", "abstract"):
            errors.append("metadata.source_verified_against must be "
                          "full_text|abstract")

    # Structured core + controlled vocabulary (B1).
    core = structured_core(body)
    if core is None:
        v2("mechanism.structured_core missing (rfp-v2 cannot be derived)")
    else:
        extra = set(core) - set(STRUCTURED_CORE_FIELDS)
        if extra:
            errors.append(f"structured_core has non-vocabulary fields {sorted(extra)}")
        for field in STRUCTURED_CORE_FIELDS:
            val = core.get(field)
            if val not in VOCAB[field]:
                errors.append(f"structured_core.{field}={val!r} not in "
                              f"controlled vocabulary {VOCAB_VERSION}")
            elif val == "unclassified_declared":
                warnings.append(f"structured_core.{field}=unclassified_declared "
                                f"forces adjudication: preflight rejects this "
                                f"entry without a recorded adjudication "
                                f"(distinct_because|variant_of)")

    # Executability (B5): in mechanism so Foundry hashes it.
    status = mech.get("executability_status")
    reqs = mech.get("operator_requirements")
    if status is None:
        v2("mechanism.executability_status required "
           "(executable_now|needs_operator:<name>|needs_precomputed_panel:<name>)")
    elif not isinstance(status, str) or not _EXEC_RE.match(status):
        errors.append(f"executability_status {status!r} malformed")
    if reqs is None:
        v2("mechanism.operator_requirements required (list, may be ['weighted_sum'])")
    elif not isinstance(reqs, list) or not all(isinstance(r, str) and r for r in reqs):
        errors.append("operator_requirements must be a list of non-empty strings")
    if isinstance(status, str) and isinstance(reqs, list):
        if status == "executable_now" and not set(reqs) <= {"weighted_sum"}:
            errors.append("executable_now but operator_requirements names "
                          f"operators beyond weighted_sum: {reqs}")
        if status.startswith("needs_operator:") and status.split(":", 1)[1] not in reqs:
            errors.append("needs_operator:<name> must name an entry in "
                          "operator_requirements")
        if (status.startswith("needs_precomputed_panel:")
                and status.split(":", 1)[1] not in reqs):
            errors.append("needs_precomputed_panel:<name> must name an entry "
                          "in operator_requirements (parity with "
                          "needs_operator:<name>)")

    # Holdout/family stamp inside mechanism (B3/F3): hashed by Foundry, so a
    # registered record itself says whether it is holdout-protected.
    hs = mech.get("holdout_status")
    if hs is None:
        v2("mechanism.holdout_status required "
           f"({HOLDOUT_STATUS_UNDECLARED}|pinned; undeclared until a holdout "
           "dataset is pinned)")
    elif hs not in HOLDOUT_STATUSES:
        errors.append(f"mechanism.holdout_status {hs!r} not in "
                      f"{sorted(HOLDOUT_STATUSES)}")
    if mech.get("family_id") != FAMILY_ID:
        v2(f"mechanism.family_id must be {FAMILY_ID!r} (one programme "
           "multiple-testing family, stamped in the hashed body)")

    # Ambiguous unchosen parameters (B7/N3): parameters only, not bucketed
    # exit descriptions ("target_or_close" is a defined exit, not a choice).
    for k, val in (mech.get("parameters") or {}).items():
        if isinstance(val, str) and "_or_" in val and not any(
                ok in val for ok in _AMBIGUOUS_OK):
            errors.append(f"ambiguous parameter parameters.{k}={val!r}: pin one "
                          f"value or split into counted variants")

    # Observations: unavailable/needs_evidence valid (B4); observed licensed/
    # PIT claims need a data_manifest_ref.
    obs_list = body.get("required_observations")
    if not isinstance(obs_list, list) or not obs_list:
        errors.append("required_observations must be a non-empty list")
    else:
        for obs in obs_list:
            if not isinstance(obs, dict):
                errors.append("each observation must be an object")
                continue
            ec = obs.get("evidence_class")
            if ec not in ("observed", "derived", "reconstructed", "inferred",
                          "unavailable", "needs_evidence"):
                errors.append(f"observation {obs.get('name')!r} evidence_class "
                              f"{ec!r} unsupported")
            if ec == "needs_evidence":
                warnings.append(
                    f"observation {obs.get('name')!r}: encode needs_evidence "
                    f"for Foundry as evidence_class='unavailable' + "
                    f"details.status='needs_evidence' (Foundry rejects the "
                    f"literal needs_evidence class); registrable either way, "
                    f"blocks evaluation")
            if ec == "observed":
                details = obs.get("details") if isinstance(obs.get("details"), dict) else {}
                ref = obs.get("data_manifest_ref") or details.get("data_manifest_ref")
                licensed = bool(details.get("licensed_or_pit")) or bool(
                    LICENSED_PIT_KW.search(str(obs.get("name", ""))))
                if licensed and not ref:
                    v2(f"observation {obs.get('name')!r} claims observed "
                       f"licensed/PIT data without data_manifest_ref "
                       f"(dataset, coverage, fields, access terms); "
                       f"downgrade to unavailable/needs_evidence or cite the manifest")

    # Falsifier structure (N1): warned, not blocking registration.
    specs = mech.get("falsifier_specs")
    if not specs:
        warnings.append("mechanism.falsifier_specs missing (metric, threshold, "
                        "alpha, cost_model_ref, regime_window) — blocking for "
                        "evaluation, not registration")
    elif isinstance(specs, list):
        for i, spec in enumerate(specs):
            if not isinstance(spec, dict):
                warnings.append(f"falsifier_specs[{i}] must be an object")
                continue
            missing = [f for f in ("metric", "threshold", "alpha",
                                   "cost_model_ref", "regime_window")
                       if spec.get(f) in (None, "")]
            if missing:
                warnings.append(f"falsifier_specs[{i}] missing {missing}")

    budget = body.get("resource_budget", {}) if isinstance(
        body.get("resource_budget"), dict) else {}
    if budget.get("max_cost_units") == 0:
        warnings.append("resource_budget.max_cost_units=0 (N4: uniform zero "
                        "budget is fiction; cost honestly or expect it ignored)")

    return {"errors": errors, "warnings": warnings,
            "data_status": data_status(body),
            "executability_status": status,
            "holdout_status": holdout_status(body),
            "unclassified_fields": unclassified_fields(body),
            # unclassified_declared forces adjudication at preflight (F2)
            "adjudication_required": bool(unclassified_fields(body)),
            "evaluable_without_holdout_pin": False}  # holdout unpinned => False


# --- Manifest ---
def manifest_digest(manifest):
    """Digest over canonical manifest excluding the manifest_digest field."""
    payload = {k: v for k, v in manifest.items() if k != "manifest_digest"}
    return _sha256_text(_canonical(payload))


def content_addressed_manifest_filename(batch_id, manifest):
    return f"manifest-{batch_id}-{manifest_digest(manifest)[:12]}.json"


def build_manifest(batch_id, entries, sidecars=None, supersedes=None,
                   holdout_id=None, cost_model_ref=None, created_date=None):
    """entries: per-candidate dicts already carrying the frozen identity
    fields. Header pins derivation versions (Legion Change 3)."""
    manifest = {
        "manifest_schema": MANIFEST_SCHEMA,
        "convention_version": CONVENTION_VERSION,
        "candidate_body_version": CANDIDATE_BODY_VERSION,
        "batch_id": batch_id,
        "family_id": FAMILY_ID,
        "supersedes": supersedes,
        "schema_version": SCHEMA_VERSION,
        "foundry_source_repo": FOUNDRY_SOURCE_REPO,
        "foundry_source_commit": FOUNDRY_SOURCE_COMMIT,
        "foundry_source_blob_sha": FOUNDRY_SOURCE_BLOB_SHA,
        "ingested_against_commit": PINNED_INTAKE_COMMIT,
        "research_fingerprint_version": RFP_VERSION,
        "structured_core_vocab_version": VOCAB_VERSION,
        "holdout": {"holdout_id": holdout_id,
                    "status": "pinned" if holdout_id else
                    "undeclared — not evaluable"},
        "cost_model_ref": cost_model_ref,
        "registration_status": "not_registered",
        "execution_authorized": False,
        "production_decision_authorized": False,
        "broker_authority": False,
        "created_date": created_date,
        "counts": {"candidates": len(entries)},
        "candidates": entries,
        "sidecars": sidecars or {},  # slug -> volatile metadata, NOT in bodies
    }
    manifest["manifest_digest"] = manifest_digest(manifest)
    return manifest


def manifest_entry(slug, fname, raw_bytes, body, adjudication=None,
                   holdout_id=None, cost_model_ref=None):
    semantic = normalize_candidate(body)
    entry = {
        "slug": slug,
        "file": fname,
        "file_digest": file_digest(raw_bytes),
        "foundry_candidate_id": semantic["candidate_id"],
        "research_fingerprint": research_fingerprint_v2(body),
        "research_fingerprint_version": RFP_VERSION,
        "evaluation_contract_hash": semantic["evaluation_contract"]["contract_hash"],
        "contract_identity_hash": contract_identity_hash(
            body, holdout_id, cost_model_ref),
        "family_id": FAMILY_ID,
        "holdout_status": holdout_status(body),
        "executability_status": executability_status(body),
        "operator_requirements": (body.get("mechanism") or {}).get(
            "operator_requirements"),
        "data_status": data_status(body),
        "data_manifest_refs": sorted({
            ref for obs in body.get("required_observations", [])
            if isinstance(obs, dict)
            for ref in [obs.get("data_manifest_ref") or
                        (obs.get("details") or {}).get("data_manifest_ref")
                        if isinstance(obs.get("details"), dict) else None]
            if ref}),
        "evaluable": evaluable(body, holdout_id),
        "adjudication": adjudication,  # {distinct_because: ...} | {variant_of: rfp}
        "source_url": (body.get("metadata") or {}).get("source_url"),
        "title": body.get("title"),
    }
    return entry


# --- Whole-batch preflight (all-or-nothing before any write) ---
def preflight_v2(manifest, candidates_dir, existing=None, strict=True):
    """Returns {status: pass|no_op|rejected, errors, flags, checked, entries}.

    existing: already-registered manifest entries (dicts with slug,
    file_digest, foundry_candidate_id, research_fingerprint, source_url,
    title).
    Dot's four offline cases: (a) slug conflict, (b) repackage flag,
    (c) exact replay = same candidate_id AND same file_digest -> no_op,
    (d) altered bytes / mismatched declared ID -> rejected.
    B1 adjudication net (F2): an in-batch rfp/source_url collision or
    title-token similarity >= TITLE_SIMILARITY_THRESHOLD requires recorded
    adjudication on BOTH entries; the same triggers vs an existing entry,
    and any unclassified_declared structured-core field, require
    adjudication on the new entry. No adjudication = rejected, not warned.
    """
    errors, flags = [], []
    existing = existing or []
    entries = manifest.get("candidates")
    if not isinstance(entries, list) or not entries:
        return {"status": "rejected", "errors": ["manifest.candidates missing/empty"],
                "flags": [], "checked": 0, "entries": []}
    # Header pins (Legion Change 3).
    for field, expected in (
            ("manifest_schema", MANIFEST_SCHEMA),
            ("schema_version", SCHEMA_VERSION),
            ("research_fingerprint_version", RFP_VERSION),
            ("candidate_body_version", CANDIDATE_BODY_VERSION),
            ("family_id", FAMILY_ID)):
        if manifest.get(field) != expected:
            errors.append(f"manifest header {field}={manifest.get(field)!r} "
                          f"!= pinned {expected!r}")
    # Vendor provenance is a pin, not a shape check (dot replay probe 3,
    # 2026-12-25): a resealed manifest claiming all-zero provenance or
    # true authority flags must be rejected, not merely well-formed.
    for field, expected in (
            ("foundry_source_repo", FOUNDRY_SOURCE_REPO),
            ("foundry_source_commit", FOUNDRY_SOURCE_COMMIT),
            ("foundry_source_blob_sha", FOUNDRY_SOURCE_BLOB_SHA),
            ("ingested_against_commit", PINNED_INTAKE_COMMIT)):
        if manifest.get(field) != expected:
            errors.append(f"manifest header {field}={manifest.get(field)!r} "
                          f"!= pinned vendor provenance {expected!r}")
    if manifest.get("manifest_digest") != manifest_digest(manifest):
        errors.append("manifest_digest mismatch (manifest altered after sealing)")
    for field in ("execution_authorized", "production_decision_authorized",
                  "broker_authority"):
        if manifest.get(field) is not False:
            errors.append(f"manifest {field} must be explicitly false, "
                          f"got {manifest.get(field)!r}")
    declared = (manifest.get("counts") or {}).get("candidates")
    if declared is not None and declared != len(entries):
        errors.append(f"counts.candidates={declared} != {len(entries)} entries")
    holdout_id = (manifest.get("holdout") or {}).get("holdout_id")

    seen = {"slug": {}, "file_digest": {}, "foundry_candidate_id": {},
            "research_fingerprint": {}, "source_url": {}}
    recomputed = []
    for entry in entries:
        slug = entry.get("slug")
        fname = entry.get("file") or f"{slug}.json"
        path = Path(candidates_dir) / Path(fname).name
        if not path.is_file():
            errors.append(f"{slug}: candidate file missing: {path}")
            continue
        raw = path.read_bytes()
        digest = file_digest(raw)
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as ex:
            errors.append(f"{slug}: invalid JSON: {ex}")
            continue
        result = validate_v2(body, mode="new" if strict else "legacy",
                             pinned_commit=manifest.get("ingested_against_commit")
                             or PINNED_INTAKE_COMMIT)
        errors.extend(f"{slug}: {e}" for e in result["errors"])
        flags.extend(f"{slug}: {w}" for w in result["warnings"])
        try:
            semantic = normalize_candidate(body)  # Foundry's own, pinned vendor
        except ValueError as ex:
            errors.append(f"{slug}: Foundry normalize_candidate failed: {ex}")
            continue
        cid = semantic["candidate_id"]
        try:
            rfp = research_fingerprint_v2(body)
        except ValueError as ex:
            errors.append(f"{slug}: {ex}")
            continue
        # Case (d): every declared identity recomputed, none trusted.
        for field, value in (("file_digest", digest),
                             ("foundry_candidate_id", cid),
                             ("research_fingerprint", rfp),
                             ("evaluation_contract_hash",
                              semantic["evaluation_contract"]["contract_hash"]),
                             ("contract_identity_hash",
                              contract_identity_hash(body, holdout_id,
                                                     manifest.get("cost_model_ref"))),
                             ("executability_status", executability_status(body)),
                             ("holdout_status", holdout_status(body)),
                             ("data_status", data_status(body))):
            if entry.get(field) != value:
                errors.append(f"{slug}: {field} mismatch declared="
                              f"{entry.get(field)!r} recomputed={value!r}")
        if entry.get("family_id") != FAMILY_ID:
            errors.append(f"{slug}: family_id must be {FAMILY_ID}")
        if not holdout_id and holdout_status(body) != HOLDOUT_STATUS_UNDECLARED:
            errors.append(f"{slug}: manifest holdout is undeclared but body "
                          f"mechanism.holdout_status="
                          f"{holdout_status(body)!r} (must stamp "
                          f"{HOLDOUT_STATUS_UNDECLARED!r})")
        if entry.get("evaluable") and not evaluable(body, holdout_id):
            errors.append(f"{slug}: stamped evaluable but executability/data/"
                          f"holdout gate fails (not-evaluable stamp required)")
        # unclassified_declared forces adjudication (B1/F2): the escape hatch
        # must not double as a dedupe escape, so this is an error, not a
        # warning, whenever the entry carries no adjudication.
        unclassified = unclassified_fields(body)
        if unclassified and not _adjudicated(entry):
            errors.append(
                f"{slug}: structured_core unclassified_declared in "
                f"{unclassified} forces adjudication "
                f"(distinct_because|variant_of); none recorded")
        rec = {"slug": slug, "file_digest": digest, "foundry_candidate_id": cid,
               "research_fingerprint": rfp,
               "source_url": (body.get("metadata") or {}).get("source_url"),
               "title": body.get("title"),
               "adjudication": entry.get("adjudication"), "body": body}
        recomputed.append(rec)
        for field in seen:
            val = rec[field]
            if val and val in seen[field] and field not in (
                    "research_fingerprint", "source_url"):
                errors.append(f"{slug}: duplicate {field} in batch "
                              f"(also {seen[field][val]})")
            if val:
                seen[field][val] = slug

    # In-batch B1 net, pairwise: rfp/source_url collisions and title-token
    # similarity require adjudication on BOTH entries (F2). Checking only
    # the later entry let an unadjudicated first entry pass clean.
    for i, a in enumerate(recomputed):
        for b in recomputed[i + 1:]:
            triggers = []
            if a["research_fingerprint"] == b["research_fingerprint"]:
                triggers.append("research_fingerprint collision")
            if a["source_url"] and a["source_url"] == b["source_url"]:
                triggers.append("source_url collision")
            sim = title_similarity(a["title"], b["title"])
            if sim >= TITLE_SIMILARITY_THRESHOLD:
                triggers.append(
                    f"title similarity {sim:.3f} >= "
                    f"{TITLE_SIMILARITY_THRESHOLD}")
            if not triggers:
                continue
            flags.append(f"{'; '.join(triggers)} in batch: {a['slug']} and "
                         f"{b['slug']}")
            for rec, other in ((a, b), (b, a)):
                if not _adjudicated({"adjudication": rec["adjudication"]}):
                    errors.append(
                        f"{rec['slug']}: {'; '.join(triggers)} with "
                        f"{other['slug']} requires adjudication on both "
                        f"entries (distinct_because|variant_of); none "
                        f"recorded on {rec['slug']}")

    ex_by_slug = {e.get("slug"): e for e in existing}
    ex_by_cid = {e.get("foundry_candidate_id"): e for e in existing}
    ex_by_rfp = {e.get("research_fingerprint"): e for e in existing}
    ex_by_url = {e.get("source_url"): e for e in existing if e.get("source_url")}
    # Case (c): exact replay = same candidate_id AND same file_digest, all rows.
    replay = (bool(recomputed) and len(recomputed) == len(entries) and all(
        r["foundry_candidate_id"] in ex_by_cid
        and ex_by_cid[r["foundry_candidate_id"]].get("file_digest") == r["file_digest"]
        for r in recomputed))
    # Slug conflict is asserted regardless of replay (dot replay probe 1,
    # 2026-12-25): exact bytes under an earlier alias do not excuse a
    # different candidate occupying the current slug, and internally
    # inconsistent ledger rows (same slug, multiple digests) must reject
    # rather than collapse last-wins in ex_by_slug.
    for r in recomputed:
        for prior in existing:
            if (prior.get("slug") == r["slug"]
                    and prior.get("file_digest") != r["file_digest"]):
                errors.append(f"{r['slug']}: slug conflict, different contents "
                              f"already registered (case a; slug is a loader/"
                              f"ledger check, invisible to Foundry)")
                break
    if not replay:
        for r in recomputed:
            prior_rfp = ex_by_rfp.get(r["research_fingerprint"])
            if prior_rfp and prior_rfp.get("foundry_candidate_id") != r["foundry_candidate_id"]:
                flags.append(f"repackaged idea flagged: {r['slug']} shares "
                             f"{r['research_fingerprint']} with existing "
                             f"{prior_rfp.get('slug')} (case b)")
                if not _adjudicated({"adjudication": r["adjudication"]}):
                    errors.append(f"{r['slug']}: rfp-v2 collision with "
                                  f"{prior_rfp.get('slug')} requires adjudication")
            prior_url = ex_by_url.get(r["source_url"]) if r["source_url"] else None
            if (prior_url and prior_url.get("foundry_candidate_id") != r["foundry_candidate_id"]
                    and not _adjudicated({"adjudication": r["adjudication"]})):
                errors.append(f"{r['slug']}: source_url already registered under "
                              f"{prior_url.get('slug')} requires adjudication "
                              f"(distinct_because|variant_of)")
            for prior_title in existing:
                if (prior_title.get("foundry_candidate_id")
                        == r["foundry_candidate_id"]):
                    continue
                sim = title_similarity(r["title"], prior_title.get("title"))
                if sim >= TITLE_SIMILARITY_THRESHOLD:
                    flags.append(
                        f"title similarity {sim:.3f} >= "
                        f"{TITLE_SIMILARITY_THRESHOLD}: {r['slug']} vs "
                        f"existing {prior_title.get('slug')}")
                    if not _adjudicated({"adjudication": r["adjudication"]}):
                        errors.append(
                            f"{r['slug']}: title similarity {sim:.3f} with "
                            f"existing {prior_title.get('slug')} requires "
                            f"adjudication (distinct_because|variant_of)")
            prior_cid = ex_by_cid.get(r["foundry_candidate_id"])
            if prior_cid and prior_cid.get("file_digest") != r["file_digest"]:
                errors.append(f"{r['slug']}: candidate_id already registered "
                              f"with different file bytes (case d: whitespace "
                              f"reformat is altered bytes, not replay)")

    status = "rejected" if errors else ("no_op" if replay else "pass")
    return {"status": status, "errors": errors, "flags": flags,
            "checked": len(recomputed),
            "entries": [{k: v for k, v in r.items() if k != "body"}
                        for r in recomputed]}


def _adjudicated(entry):
    adj = entry.get("adjudication")
    return isinstance(adj, dict) and bool(
        adj.get("distinct_because") or adj.get("variant_of"))


# --- Registration loader: idempotency + partial-failure resume ---
class RegistrationError(RuntimeError):
    pass


def register_batch(manifest, candidates_dir, foundry_store, evaluator_store,
                   journal, existing=None):
    """Register a preflighted batch. Store order per candidate, in manifest
    order: Foundry register() first, then evaluator register_candidate().
    Idempotency key = foundry_candidate_id. `journal` is a caller-owned list
    of receipt dicts persisted by the caller after each append (append-only);
    resume = call again with the same journal: completed pairs are skipped,
    a half-done pair replays the missing store only (both stores are
    idempotent on identical semantic bytes, integrity-error on divergence).

    Partial meanings: foundry_only = in Foundry, not yet in evaluator
    (resume completes it; never evaluate from Foundry alone);
    evaluator_only must never occur (order prevents it) and is an error if
    observed in the journal. NOT_EXECUTABLE_YET / needs_evidence candidates
    register in both stores stamped not-evaluable; the evaluation gate, not
    registration, refuses them — loudly, distinct from falsified.
    """
    pre = preflight_v2(manifest, candidates_dir, existing=existing)
    if pre["status"] == "rejected":
        raise RegistrationError(f"preflight rejected: {pre['errors']}")
    done = {}
    for row in journal:
        done.setdefault(row["foundry_candidate_id"], set()).add(row["store"])
    # Pin every candidate's bytes in memory BEFORE any store call, and
    # re-verify the on-disk SHA-256 immediately before each store call
    # (dot replay probe 2, 2026-12-25): a file mutated after whole-batch
    # preflight — e.g. by an earlier candidate's register callback — must
    # halt registration, never register under a stale digest. Semantic ID
    # alone cannot catch whitespace/byte mutation.
    pinned = {}
    for entry in manifest["candidates"]:
        path = Path(candidates_dir) / Path(entry["file"]).name
        raw = path.read_bytes()
        if file_digest(raw) != entry["file_digest"]:
            raise RegistrationError(
                f"{entry['slug']}: file_digest drifted since preflight "
                f"(pinned bytes != manifest); refusing to register")
        body = json.loads(raw.decode("utf-8"))
        if foundry_candidate_id(body) != entry["foundry_candidate_id"]:
            raise RegistrationError(
                f"{entry['slug']}: candidate_id drifted since preflight")
        pinned[entry["foundry_candidate_id"]] = (path, body)

    def _recheck_on_disk(entry):
        path, _ = pinned[entry["foundry_candidate_id"]]
        if file_digest(path.read_bytes()) != entry["file_digest"]:
            raise RegistrationError(
                f"{entry['slug']}: candidate file mutated during "
                f"registration (file_digest mismatch immediately before "
                f"store call); halting — journal resume after restore")

    receipts = []
    for entry in manifest["candidates"]:
        slug, cid = entry["slug"], entry["foundry_candidate_id"]
        stores_done = done.get(cid, set())
        if "evaluator" in stores_done and "foundry" not in stores_done:
            raise RegistrationError(
                f"{slug}: evaluator_only partial state violates store order")
        if {"foundry", "evaluator"} <= stores_done:
            receipts.append({"slug": slug, "foundry_candidate_id": cid,
                             "status": "already_registered_no_op"})
            continue
        body = pinned[cid][1]
        if "foundry" not in stores_done:
            _recheck_on_disk(entry)
            result = foundry_store.register(body)
            journal.append({"foundry_candidate_id": cid, "slug": slug,
                            "store": "foundry",
                            "idempotent": bool(result.get("idempotent"))})
        if "evaluator" not in stores_done:
            _recheck_on_disk(entry)
            result = evaluator_store.register_candidate(body)
            journal.append({"foundry_candidate_id": cid, "slug": slug,
                            "store": "evaluator",
                            "idempotent": bool(result.get("idempotent")),
                            "evaluable": bool(entry.get("evaluable")),
                            "disposition": ("evaluable" if entry.get("evaluable")
                                            else "NOT_EXECUTABLE_YET_or_"
                                                 "needs_evidence_or_holdout_undeclared")})
        receipts.append({"slug": slug, "foundry_candidate_id": cid,
                         "status": "registered",
                         "evaluable": bool(entry.get("evaluable"))})
    return {"status": "no_op" if pre["status"] == "no_op" and all(
                r["status"] == "already_registered_no_op" for r in receipts)
            else "registered",
            "receipts": receipts, "journal_rows": len(journal)}


# --- Ledger append-only migration (spec: CONVENTION-V2 §9) ---
def ledger_backfill_rows(intake_dir, existing_rows):
    """Build append-only identity_backfill rows (slug/path/digest/IDs) for
    candidate files not yet carrying them. Never edits existing rows; the
    caller appends. Legacy bodies get rfp-v1 recorded as legacy and rfp-v2
    only if a structured_core exists (never invented)."""
    known_digests = {r.get("file_digest") for r in existing_rows if r.get("file_digest")}
    rows = []
    for path in sorted(Path(intake_dir).glob("*/*.json")):
        raw = path.read_bytes()
        digest = file_digest(raw)
        if digest in known_digests:
            continue
        body = json.loads(raw.decode("utf-8"))
        row = {
            "row_type": "identity_backfill_v2",
            "slug": path.stem,
            "lane": path.parent.name,
            "path": f"intake/{path.parent.name}/{path.name}",
            "file_digest": digest,
            "foundry_candidate_id": foundry_candidate_id(body),
            "research_fingerprint_v1_legacy": research_fingerprint_v1_legacy(body),
            "research_fingerprint": (research_fingerprint_v2(body)
                                     if structured_core(body) else None),
            "family_id": FAMILY_ID,
            "title": body.get("title"),
            "source_url": (body.get("metadata") or {}).get("source_url"),
        }
        rows.append(row)
    return rows


def main(argv):
    if len(argv) >= 3 and argv[1] == "validate":
        bad = 0
        for name in argv[2:]:
            body = json.loads(Path(name).read_text(encoding="utf-8"))
            result = validate_v2(body)
            print(f"{'BAD' if result['errors'] else 'OK '} {name} "
                  f"data={result['data_status']} exec={result['executability_status']}")
            for e in result["errors"]:
                print(f"    - {e}")
            for w in result["warnings"]:
                print(f"    ! {w}")
            bad += bool(result["errors"])
        return 1 if bad else 0
    if len(argv) == 4 and argv[1] == "preflight":
        manifest = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
        result = preflight_v2(manifest, argv[3])
        print(json.dumps(result, indent=2))
        return 0 if result["status"] in ("pass", "no_op") else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
