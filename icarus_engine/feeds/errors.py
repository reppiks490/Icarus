"""One failure taxonomy for every market-data adapter.

A feed failure has to be machine-readable. A job receipt, the doctor, or an
operator needs to know whether the provider was unreachable, rate-limiting, the
credential was missing, or the payload was unusable; parsing English messages is
not a contract.

Every adapter raises :class:`FeedError` (or a subclass) at its public boundary.
Each error carries a stable code from :data:`CODES`, the provider name, whether a
retry can succeed, a JSON-safe context mapping, and the original exception as
``__cause__`` where one exists. The code set is closed: an unknown code fails
closed instead of entering an evidence receipt.

``FeedError`` derives from ``RuntimeError`` so existing callers that catch
``RuntimeError`` keep working. Classes also mix in the native base their adapter
previously raised: ``ValueError`` for configuration and record validation,
``TimeoutError`` for timeouts, and ``OSError`` for local file failures.

This taxonomy states *why data was not delivered*. It is not evidence of
provider entitlement, freshness, authenticity, or execution authority, and a
non-retryable code does not mean the underlying data is unavailable forever.
"""
from __future__ import annotations

import json
import math
import socket
import urllib.error
from contextlib import contextmanager
from typing import Any, Mapping

__all__ = [
    "SCHEMA",
    "CODES",
    "RETRYABLE_CODES",
    "FeedError",
    "FeedConfigError",
    "FeedDependencyError",
    "FeedCredentialError",
    "FeedAuthenticationError",
    "FeedPermissionError",
    "FeedRateLimitError",
    "FeedHttpStatusError",
    "FeedTransportError",
    "FeedTimeoutError",
    "FeedResponseError",
    "FeedUnavailableError",
    "FeedIntegrityError",
    "FeedClosedError",
    "FeedDataError",
    "FeedFileError",
    "classify_feed_error",
    "feed_failure",
    "feed_boundary",
]

SCHEMA = "icarus-feed-failure-v1"

#: Closed set of failure codes. The wording states the observed cause, not a
#: judgement about the provider or the instrument.
CODES = {
    "feed_configuration": "adapter settings or caller arguments are invalid",
    "feed_dependency_missing": "an optional provider SDK or package is not installed",
    "feed_credential_missing": "a required provider credential is absent",
    "feed_authentication": "the provider rejected the credential",
    "feed_permission": "the credential lacks provider entitlement for this request",
    "feed_rate_limited": "the provider rate-limited the request",
    "feed_http_status": "the provider answered with an unusable HTTP status",
    "feed_transport": "DNS, TLS, or socket failure before a usable response",
    "feed_timeout": "the provider did not answer within the adapter timeout",
    "feed_malformed_response": "the provider answered with an unusable payload",
    "feed_unavailable": "no data, a dead session, or a refused subscription",
    "feed_integrity": "the response broke a stated integrity or completeness contract",
    "feed_closed": "the adapter was used after close",
    "feed_file_unreadable": "a local feed file could not be read",
    "feed_data_invalid": "rows or records are invalid for the requested use",
}

#: Codes where a later identical request may succeed without operator action.
RETRYABLE_CODES = frozenset({"feed_transport", "feed_timeout", "feed_rate_limited"})


def _plain(value: Any) -> Any:
    """Keep context strict-JSON-serializable without hiding the value type."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    return str(value)


class FeedError(RuntimeError):
    """Typed feed failure; see the module docstring.

    ``detail`` is the human-readable message and is also ``str(error)``, so
    callers that log the exception see the same text as before this taxonomy.
    """

    default_code = "feed_unavailable"

    def __init__(
        self,
        detail: Any,
        *,
        code: str | None = None,
        provider: str = "",
        retryable: bool | None = None,
        context: Mapping[str, Any] | None = None,
    ) -> None:
        text = str(detail).strip()
        if not text:
            raise ValueError("a feed failure needs a non-empty detail")
        chosen = str(code or self.default_code)
        if chosen not in CODES:
            raise ValueError(f"unknown feed failure code {chosen!r}")
        self.code = chosen
        self.provider = str(provider or "")
        self.detail = text
        self.retryable = chosen in RETRYABLE_CODES if retryable is None else bool(retryable)
        self.context = {str(key): _plain(value) for key, value in dict(context or {}).items()}
        super().__init__(text)

    def to_dict(self) -> dict[str, Any]:
        """The failure as a receipt-safe record; never an authorization."""
        return {
            "schema_version": SCHEMA,
            "provider": self.provider,
            "code": self.code,
            "detail": self.detail,
            "retryable": self.retryable,
            "context": dict(self.context),
            "authority": "feed_failure_only",
            "execution_authorized": False,
            "production_decision_authorized": False,
        }


class FeedConfigError(FeedError, ValueError):
    """Invalid adapter settings or caller arguments (also a ``ValueError``)."""

    default_code = "feed_configuration"


class FeedDependencyError(FeedConfigError):
    """An optional provider SDK/package is not installed."""

    default_code = "feed_dependency_missing"


class FeedCredentialError(FeedConfigError):
    """A required provider credential is absent, not invalid."""

    default_code = "feed_credential_missing"


class FeedAuthenticationError(FeedError):
    """The provider rejected the credential (for example HTTP 401)."""

    default_code = "feed_authentication"


class FeedPermissionError(FeedError):
    """The credential is valid but not entitled to this request (HTTP 403)."""

    default_code = "feed_permission"


class FeedRateLimitError(FeedError):
    """The provider rate-limited the request (HTTP 429); retry later."""

    default_code = "feed_rate_limited"


class FeedHttpStatusError(FeedError):
    """The provider answered with a non-retryable or unexpected HTTP status."""

    default_code = "feed_http_status"


class FeedTransportError(FeedError):
    """DNS, TLS, or socket failure before a usable response."""

    default_code = "feed_transport"


class FeedTimeoutError(FeedError, TimeoutError):
    """The provider did not answer within the adapter timeout."""

    default_code = "feed_timeout"


class FeedResponseError(FeedError):
    """The provider answered but the payload could not be used."""

    default_code = "feed_malformed_response"


class FeedUnavailableError(FeedError):
    """No data, a dead session, or a refused subscription."""

    default_code = "feed_unavailable"


class FeedIntegrityError(FeedError):
    """The response broke a stated integrity or completeness contract."""

    default_code = "feed_integrity"


class FeedClosedError(FeedError):
    """The adapter was used after ``close()``."""

    default_code = "feed_closed"


class FeedDataError(FeedError, ValueError):
    """A row or record is invalid for the requested use (also a ``ValueError``)."""

    default_code = "feed_data_invalid"


class FeedFileError(FeedError, OSError):
    """A local feed file could not be read (also an ``OSError``)."""

    default_code = "feed_file_unreadable"


def classify_feed_error(
    exc: BaseException,
    *,
    provider: str = "",
    detail: Any = None,
    context: Mapping[str, Any] | None = None,
) -> FeedError:
    """Map a native exception onto the taxonomy, preserving the original cause.

    An existing :class:`FeedError` is returned unchanged except for its provider
    when that was blank. Classification is deliberately conservative: an
    unrecognized exception becomes ``feed_unavailable`` rather than being
    relabelled as transport, credential, or entitlement failure.
    """
    if isinstance(exc, FeedError):
        if provider and not exc.provider:
            exc.provider = str(provider)
        return exc

    base_context = dict(context or {})
    if isinstance(exc, urllib.error.HTTPError):
        status = int(exc.code)
        base_context["status"] = status
        cls = {
            401: FeedAuthenticationError,
            403: FeedPermissionError,
            429: FeedRateLimitError,
        }.get(status, FeedHttpStatusError)
        return cls(
            detail or f"HTTP {status} from provider",
            provider=provider,
            retryable=(status == 429 or status >= 500),
            context=base_context,
        )

    if isinstance(exc, (TimeoutError, socket.timeout)):
        return FeedTimeoutError(
            detail or f"provider timed out: {exc}",
            provider=provider,
            context=base_context,
        )

    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, (TimeoutError, socket.timeout)):
            return FeedTimeoutError(
                detail or f"provider timed out: {reason}",
                provider=provider,
                context=base_context,
            )
        return FeedTransportError(
            detail or f"provider unreachable: {reason}",
            provider=provider,
            context=base_context,
        )

    if isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError)):
        return FeedResponseError(
            detail or f"provider returned malformed data: {exc}",
            provider=provider,
            context=base_context,
        )

    if isinstance(exc, OSError):
        return FeedTransportError(
            detail or f"transport failure: {exc}",
            provider=provider,
            context=base_context,
        )

    return FeedUnavailableError(
        detail or f"{type(exc).__name__}: {exc}",
        provider=provider,
        context=base_context,
    )


def feed_failure(exc: BaseException, *, provider: str = "") -> dict[str, Any]:
    """Return a receipt-safe failure record for any exception."""
    return classify_feed_error(exc, provider=provider).to_dict()


@contextmanager
def feed_boundary(provider: str, *, detail: str | None = None):
    """Translate native exceptions raised inside the block onto the taxonomy.

    A typed :class:`FeedError` passes through unchanged. Every other exception
    is classified with the original exception kept as ``__cause__``, so a call
    site can add one boundary without repeating the try/except mapping.
    """
    try:
        yield
    except FeedError:
        raise
    except Exception as exc:
        raise classify_feed_error(exc, provider=provider, detail=detail) from exc
