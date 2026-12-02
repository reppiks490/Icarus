# Feed failure taxonomy

One typed failure surface for every market-data adapter. A caller that needs to
know *why* a feed did not deliver reads a stable code instead of parsing English.

Implementation: [`icarus_engine/feeds/errors.py`](../../icarus_engine/feeds/errors.py).
Tests: [`tests_engine/test_feed_errors.py`](../../tests_engine/test_feed_errors.py).

## Record shape

```json
{
  "schema_version": "icarus-feed-failure-v1",
  "provider": "yahoo",
  "code": "feed_timeout",
  "detail": "Yahoo GET failed: timed out",
  "retryable": true,
  "context": {"url": "https://query1.finance.yahoo.com/..."},
  "authority": "feed_failure_only",
  "execution_authorized": false,
  "production_decision_authorized": false
}
```

`FeedError.to_dict()` produces this record. `feed_failure(exc)` classifies any
native exception into it. The record is serializable with `json.dumps`; context
values that are not JSON primitives are stored as strings.

## Codes

| Code | Default class | Retryable | Meaning |
|---|---|---|---|
| `feed_configuration` | `FeedConfigError` | no | Adapter settings or caller arguments are invalid. |
| `feed_dependency_missing` | `FeedDependencyError` | no | An optional provider SDK/package is not installed. |
| `feed_credential_missing` | `FeedCredentialError` | no | A required provider credential is absent. |
| `feed_authentication` | `FeedAuthenticationError` | no | The provider rejected the credential (HTTP 401). |
| `feed_permission` | `FeedPermissionError` | no | The credential lacks entitlement for this request (HTTP 403). |
| `feed_rate_limited` | `FeedRateLimitError` | yes | The provider rate-limited the request (HTTP 429). |
| `feed_http_status` | `FeedHttpStatusError` | 5xx only | The provider answered with an unusable HTTP status. |
| `feed_transport` | `FeedTransportError` | yes | DNS, TLS, or socket failure before a usable response. |
| `feed_timeout` | `FeedTimeoutError` | yes | The provider did not answer within the adapter timeout. |
| `feed_malformed_response` | `FeedResponseError` | no | The provider answered with an unusable payload. |
| `feed_unavailable` | `FeedUnavailableError` | no | No data, a dead session, or a refused subscription. |
| `feed_integrity` | `FeedIntegrityError` | no | The response broke a stated integrity/completeness contract. |
| `feed_closed` | `FeedClosedError` | no | The adapter was used after `close()`. |
| `feed_file_unreadable` | `FeedFileError` | no | A local feed file could not be read. |
| `feed_data_invalid` | `FeedDataError` | no | Rows or records are invalid for the requested use. |

The code set is closed: constructing a `FeedError` with an unknown code raises
`ValueError`. An unrecognized native exception is classified as
`feed_unavailable`, never relabelled as transport, credential, or entitlement
failure.

## Adapter coverage

| Boundary | What raises a typed failure |
|---|---|
| `feeds.http_json` (Coinbase, Kraken) | transport, timeout, rate-limit, HTTP status, malformed JSON after retries. |
| Coinbase candles/ticker | malformed candle rows, missing/invalid `quote_increment`. |
| Kraken OHLC/ticker | the shared `http_json` taxonomy. |
| Yahoo `_get`/`_chart` | transport, timeout, rate-limit, malformed JSON, non-HTTPS redirect, oversized response, non-object chart payload, "no data". |
| FMP `_get`/`candles` | missing credential, transport/HTTP status, malformed JSON, oversized/redirected response, invalid row list/OHLCV. |
| Databento adapter | bad dataset/roll rule, missing credential, missing SDK, closed adapter, invalid record price, unsupported aggregation/schema/include_depth, historical `get_range` failure, depth subscribe failure, dead or broken live/depth session, snapshot live-session failure, snapshot timeout, lifecycle stop/terminate failure in `stop_live`/`close`, missing `RecordFlags.F_LAST`. |
| Databento/Coinbase event adapters | missing SDK, unavailable stream, Databento history SDK failure, event-queue overflow, Coinbase trades-page network/HTTP failure, malformed Coinbase page/trade row, invalid Databento trade record, invalid trade price/alignment, invalid aggregated event bar. |
| Local CSV (`bars.py`) | unreadable file (`FeedFileError`, code `feed_file_unreadable`), undecodable text, ambiguous columns, missing OHLC columns, subsecond clocks, nonfinite/impossible prices, invalid volume, conflicting rows. |
| Argument validation | Coinbase/Kraken/Yahoo reject an unsupported granularity or interval as `feed_configuration` before any request. Databento rejects a bad dataset, roll rule, schema, or `include_depth` the same way. |
| Kraken rows | malformed OHLC payloads are `feed_data_invalid` instead of a raw conversion error. |

## Compatibility

`FeedError` derives from `RuntimeError`, so existing `except RuntimeError`
handlers continue to catch feed failures. Individual classes also mix in the
native base their adapter previously raised:

- configuration and data validation → `ValueError`
- timeouts → `TimeoutError`
- local file failures → `OSError`

`str(error)` is the human detail, unchanged from the previous messages, so log
text and message-based assertions keep working.

## Consumer

`AssetRunner._feed_failed` stores the record for the exception that caused a
poll failure, and `summary()["feed_failure"]` exposes it through the dashboard
status surface. The human `last_error` string is unchanged, so existing UI and
log consumers keep working. A later successful poll clears the record. The
record carries no authority and never promotes a provider failure into a
trading decision.

## Limits

- The taxonomy says why delivery failed. It is **not** evidence of provider
  entitlement, authentication, freshness, bar finality, or data quality.
- `retryable` is a default hint, not a promise: a rate-limited request can still
  fail after the retry, and a non-retryable 404 can become available after a
  provider change.
- A malformed record inside a streaming callback is recorded in the adapter's
  error status instead of terminating the session; that status is not the same
  as a delivery failure raised to the caller.
- A typed failure grants no execution or production-decision authority.
- Declared minimum-data contracts are separate: see
  [`icarus_engine/data_contract.py`](../../icarus_engine/data_contract.py).

## Verification

```bash
TZ=UTC .venv/bin/python -m pytest tests_engine/test_feed_errors.py -q -o addopts=''
```

The adapter-level tests exercise the boundaries without network access; they do
not prove live provider behavior.
