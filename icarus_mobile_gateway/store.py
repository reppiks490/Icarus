"""Persist paired devices and their hashed refresh tokens."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Iterable


def _hash_refresh(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class DeviceStore:
    def __init__(self, path: str | os.PathLike[str]) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        if not self.path.exists():
            self._write({"version": 1, "devices": {}})

    def _read(self) -> dict[str, Any]:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError as ex:
            raise ValueError("mobile device store is missing; refusing to forget paired devices") from ex
        except json.JSONDecodeError as ex:
            raise ValueError("mobile device store is corrupt") from ex
        if (
            not isinstance(value, dict)
            or value.get("version") != 1
            or not isinstance(value.get("devices"), dict)
            or any(not isinstance(row, dict) for row in value["devices"].values())
        ):
            raise ValueError("mobile device store is corrupt")
        return value

    def _write(self, value: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def pair(self, name: str, *, scope: str = "native") -> tuple[str, str]:
        if scope not in {"native", "observer"}:
            raise ValueError("invalid device scope")
        label = " ".join(str(name or "").strip().split())[:80] or "ICARUS Mobile"
        device_id = secrets.token_urlsafe(12)
        refresh = secrets.token_urlsafe(32)
        now = int(time.time())
        with self._lock:
            state = self._read()
            devices = state["devices"]
            active_count = sum(1 for row in devices.values() if not row.get("revoked_at"))
            if active_count >= 64:
                raise ValueError("mobile device limit reached")
            devices[device_id] = {
                "name": label,
                "scope": scope,
                "refresh_hash": _hash_refresh(refresh),
                "created_at": now,
                "last_refresh_at": now,
                "revoked_at": None,
            }
            self._write(state)
        return device_id, refresh

    def rotate_refresh(self, device_id: str, refresh_token: str) -> str:
        with self._lock:
            state = self._read()
            row = state["devices"].get(device_id)
            if not isinstance(row, dict) or row.get("revoked_at"):
                raise ValueError("unknown or revoked device")
            expected = str(row.get("refresh_hash") or "")
            supplied = _hash_refresh(str(refresh_token or ""))
            if not expected or not hmac.compare_digest(expected, supplied):
                raise ValueError("invalid refresh credential")
            new_token = secrets.token_urlsafe(32)
            row["refresh_hash"] = _hash_refresh(new_token)
            row["last_refresh_at"] = int(time.time())
            self._write(state)
            return new_token

    def active(self, device_id: str) -> bool:
        with self._lock:
            row = self._read()["devices"].get(device_id)
            return isinstance(row, dict) and not bool(row.get("revoked_at"))

    def scope(self, device_id: str) -> str | None:
        with self._lock:
            row = self._read()["devices"].get(device_id)
            if not isinstance(row, dict) or row.get("revoked_at"):
                return None
            value = row.get("scope", "native")
            return value if isinstance(value, str) and value in {"native", "observer"} else None

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            state = self._read()
            row = state["devices"].get(device_id)
            if not isinstance(row, dict) or row.get("revoked_at"):
                return False
            row["revoked_at"] = int(time.time())
            self._write(state)
            return True

    def set_push(self, device_id: str, token: str, platform: str, topics: list[str] | None = None) -> dict[str, Any]:
        clean_topics = sorted(set(topics or ["system"]))
        if any(topic not in {"system"} for topic in clean_topics):
            raise ValueError("unsupported notification topic")
        with self._lock:
            state = self._read()
            row = state["devices"].get(device_id)
            if not isinstance(row, dict) or row.get("revoked_at"):
                raise ValueError("unknown or revoked device")
            row["push"] = {
                "token": str(token),
                "platform": str(platform),
                "topics": clean_topics,
                "updated_at": int(time.time()),
            }
            self._write(state)
            return self.push_status(device_id)

    def clear_push(self, device_id: str) -> bool:
        with self._lock:
            state = self._read()
            row = state["devices"].get(device_id)
            if not isinstance(row, dict) or row.get("revoked_at"):
                return False
            existed = isinstance(row.get("push"), dict)
            row.pop("push", None)
            self._write(state)
            return existed

    def retire_push_tokens(self, tokens: Iterable[str]) -> list[str]:
        """Drop push registrations Expo has declared permanently dead.

        Returns the affected device ids; token values are never logged here.
        """
        wanted = {str(token).strip() for token in tokens if str(token).strip()}
        if not wanted:
            return []
        with self._lock:
            state = self._read()
            removed: list[str] = []
            for device_id, row in state["devices"].items():
                if not isinstance(row, dict):
                    continue
                push = row.get("push")
                if not isinstance(push, dict):
                    continue
                if str(push.get("token") or "").strip() not in wanted:
                    continue
                row.pop("push", None)
                removed.append(device_id)
            if removed:
                self._write(state)
            return removed

    def push_status(self, device_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._read()["devices"].get(device_id)
            push = row.get("push") if isinstance(row, dict) else None
            if not isinstance(push, dict):
                return {"enabled": False, "topics": []}
            return {
                "enabled": True,
                "platform": push.get("platform"),
                "topics": list(push.get("topics") or []),
                "updated_at": push.get("updated_at"),
            }

    def push_targets(self, topic: str = "system") -> list[str]:
        with self._lock:
            out: list[str] = []
            for row in self._read()["devices"].values():
                if not isinstance(row, dict) or row.get("revoked_at"):
                    continue
                push = row.get("push")
                if not isinstance(push, dict) or topic not in (push.get("topics") or []):
                    continue
                token = str(push.get("token") or "").strip()
                if token:
                    out.append(token)
            return out

    def list_devices(self) -> list[dict[str, Any]]:
        with self._lock:
            devices = self._read()["devices"]
            out = []
            for device_id, row in devices.items():
                out.append({
                    "device_id": device_id,
                    "name": row.get("name"),
                    "scope": row.get("scope", "native"),
                    "created_at": row.get("created_at"),
                    "last_refresh_at": row.get("last_refresh_at"),
                    "revoked_at": row.get("revoked_at"),
                    "active": not bool(row.get("revoked_at")),
                    "push_enabled": isinstance(row.get("push"), dict),
                })
            return sorted(out, key=lambda row: int(row.get("created_at") or 0), reverse=True)
