"""One redaction boundary for public bridge/demo output.

Journal rows are user-controlled: a secret may appear in a field whose name is
not itself secret-shaped.  Public routes therefore redact both secret-shaped
keys and configured secret values anywhere in a nested payload.
"""
from __future__ import annotations

import re
from typing import Any

SECRET_KEYS = {
    "secret", "token", "password", "api_key", "apikey", "authorization",
    "webhook_secret", "admin_token", "access_token", "refresh_token",
}
SECRET_TEXT = re.compile(r"(?i)\b(secret|token|password|api[_-]?key)\b\s*[=:]\s*[^\s,;]+")


def redact(value: Any, cfg: Any = None) -> Any:
    """Return a recursively sanitized copy of a public payload."""
    if isinstance(value, dict):
        return {str(k): ("[redacted]" if str(k).lower() in SECRET_KEYS else redact(v, cfg))
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v, cfg) for v in value]
    if isinstance(value, str):
        clean = SECRET_TEXT.sub(lambda m: f"{m.group(1)}=[redacted]", value)
        if cfg is not None:
            for secret in (getattr(cfg, "webhook_secret", ""), getattr(cfg, "admin_token", "")):
                if secret:
                    clean = clean.replace(str(secret), "[redacted]")
        return clean
    if cfg is not None and value is not None:
        text = str(value)
        if any(secret and text == str(secret)
               for secret in (getattr(cfg, "webhook_secret", ""), getattr(cfg, "admin_token", ""))):
            return "[redacted]"
    return value


def public_alert(row: dict, cfg: Any = None) -> dict:
    """Dashboard alert projection: raw payloads never leave the bridge."""
    return redact({k: v for k, v in dict(row).items() if k != "raw"}, cfg)
