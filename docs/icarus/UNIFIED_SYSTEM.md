# Unified System

The dashboard and Blackbox Atlas link to `/unified-system`. The workspace combines the full Adaptive Brain subsystem registry with the Blackbox, Horizon, RIOS, Oracle Phase XXII, Science and Causal Router research views. It displays the existing main-workspace AION and NEXUS monitor receipts, the pinned Engine corpus receipts, Supermesh-X catalog receipts and the five-stage synthetic replay. A receipt can cover a historical benchmark, an offline audit or a current monitor cache. Its scope is shown beside its status.

The owner-authenticated GET route `/api/unified-system` reads the main research journal. The optional `as_of` selector uses an ISO 8601 timestamp with a timezone. Historical mode only shows journal information recorded by the cutoff. Current package receipts and live cache reads are omitted in that mode. If the bounded journal tail omits history or contains invalid records, the response marks it partial and withholds aggregate stances.

## Connecting subsystem contributions

The existing `/admin/brain/event` owner route and `record_brain_event` writer accept subsystem reports. A report with a `details.unified_claim` object can appear in the combined findings. Use a registered subsystem ID as `subject` and exact SHA-256 identities in the event's `evidence`. This is a schema example, so real reports must use their actual observation time, evidence digests and declared context.

```json
{
  "kind": "subsystem",
  "subject": "aion",
  "status": "observed",
  "summary": "Point-in-time feature availability for the frozen synthetic control cohort",
  "evidence": ["0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"],
  "details": {
    "unified_claim": {
      "schema": "icarus-comparable-claim-v1",
      "question": "availability-control",
      "context": "synthetic-panel-frozen-population-v1",
      "horizon_seconds": 60,
      "stance": 0.5,
      "confidence": 0.75,
      "observed_at": "2026-12-09T00:00:00Z"
    }
  }
}
```

The question, context and horizon must agree exactly. Producers should encode their evaluation protocol and observational population in the context identifier. The projector uses the latest recorded report from each source at the cutoff, retaining simultaneously recorded reports when applicable. Evidence with shared SHA-256 lineage is grouped transitively. A group contributes one representative. Opposing stances remain visible and suppress the aggregate stance. The confidence reported by producers is uncalibrated. This route supplies research context with execution and production decision authority set to false.

## Replay and studies

See [Unified replay](UNIFIED_REPLAY.md) for the synthetic input and pinned runner. The dashboard compares ordinary availability delays with a matched timely-input control, then shows paired bounds with unknown outcomes and with abstentions counted as misses.

Independent follow-up studies can extend this replay with a freshly frozen opportunity set. Change the availability schedule with the policy held fixed to measure timing effects. Compare a small predeclared set of abstention thresholds separately with the timing schedule held fixed. Record selection coverage and full-denominator bounds together.

## Invocation record

| Capability | Scope and observed result |
|---|---|
| GitHub connector | `github_fetch` verified Atlas merge and the active main revision. `github_fetch_file` checked the active coordination board. The Git data methods publish a review branch and preserve the tested tree identity. |
| Repository CLI | Git checked out the four known sibling revisions. ripgrep traced evidence, clocks and authorization paths. |
| Codex collaboration | An independent parallel workstream executed the five-stage replay and audited the workspace contract. |
| Python, SQLite and NumPy | Native CSV audit, AION ledgers, DAEDALUS folds, Causal Router decisions and Horizon bounds executed over synthetic data. No models or providers were called. |
| Node and local HTTP tests | Syntax, response types, route authorization and replay-data binding were checked. |
| Playwright and cloud browser | The local Playwright package was present with no usable browser executable. The cloud browser could not reach the isolated loopback preview. |
| Plugin discovery | Searches for Serena, Ruflo, REA and Microsoft RD-Agent returned no callable matching connector. No invocations of those four tools are claimed. |
