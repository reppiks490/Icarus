"""Account-scoped, read-only connections and fail-closed policy preflight.

No order, cancel, flatten, enrollment, or live-arming method exists here. A
successful account read is neither execution authority nor verified compliance.
"""
from __future__ import annotations

import base64
import copy
from contextlib import closing, contextmanager
from datetime import datetime
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import stat
import sqlite3
import threading
import time
import urllib.request
import uuid
from zoneinfo import ZoneInfo

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
_FIELDS = {"id", "alias", "platform", "environment", "firm", "program", "credential_refs", "credentials", "account_selector"}
_REFS = {
    "alpaca_paper": {"api_key": "ALPACA_API_KEY", "secret_key": "ALPACA_SECRET_KEY"},
    "projectx_topstep": {"api_key": "PROJECTX_API_KEY", "username": "PROJECTX_USERNAME"},
    "tradovate_readonly": {"username": "TRADOVATE_USERNAME", "password": "TRADOVATE_PASSWORD", "app_id": "TRADOVATE_APP_ID", "app_version": "TRADOVATE_APP_VERSION", "cid": "TRADOVATE_CID", "sec": "TRADOVATE_SEC", "device_id": "TRADOVATE_DEVICE_ID"},
}
_URL = "https://paper-api.alpaca.markets/v2/account"
_PROJECTX_AUTH = "https://api.topstepx.com/api/Auth/loginKey"
_PROJECTX_ACCOUNTS = "https://api.topstepx.com/api/Account/search"
_TRADOVATE_FIRMS = {"apex": "Apex Trader Funding", "lucid": "Lucid Trading", "myfundedfutures": "My Funded Futures", "goat": "Goat Funded Futures", "tradeify": "Tradeify", "takeprofittrader": "Take Profit Trader"}
_LOCKS = {}
_LOCK_GUARD = threading.Lock()
_LIMIT = 1_048_576
_STORED_FIELDS = (_FIELDS - {"credentials"}) | {"revision", "status", "readback", "account_fingerprint", "last_read_at", "secret_ref"}


def _validate_stored(row):
    for name, limit in (("alias", 200), ("platform", 64), ("environment", 32), ("firm", 100), ("program", 100)):
        _label(row[name], limit)
    if row["environment"] not in {"paper", "simulated", "evaluation", "funded", "demo"}:
        raise ValueError("invalid account environment")
    if row["platform"] == "alpaca_paper" and row["environment"] != "paper":
        raise ValueError("invalid Alpaca environment")
    _validate_selector(row["platform"], row["environment"], row["firm"], row["account_selector"])
    refs = row["credential_refs"]
    approved = _REFS.get(row["platform"], {})
    if not isinstance(refs, dict) or any(approved.get(k) != v for k, v in refs.items()):
        raise ValueError("invalid stored credential references")
    secret_ref = row["secret_ref"]
    if secret_ref is not None and (not isinstance(secret_ref, str) or re.fullmatch(re.escape(row["id"]) + r"\.[0-9a-f]{32}\.enc", secret_ref) is None or refs or not approved):
        raise ValueError("invalid immutable credential reference")
    if type(row["revision"]) is not int or row["revision"] < 1:
        raise ValueError("invalid account state")
    if row["status"] not in {"CONFIGURED", "INVENTORY_ONLY", "UNSUPPORTED", "MISSING_CREDENTIALS", "ACCOUNT_IDENTITY_MISMATCH", "DUPLICATE_ACCOUNT", "CONNECTED_READ_ONLY", "READBACK_FAILED", "SUBSCRIPTION_REQUIRED", "AGREEMENTS_REQUIRED", "AUTHENTICATION_FAILED", "API_ACCESS_DISABLED"}:
        raise ValueError("invalid connection status")
    fingerprint = row["account_fingerprint"]
    if fingerprint is not None and (not isinstance(fingerprint, str) or re.fullmatch(r"[0-9a-f]{64}", fingerprint) is None):
        raise ValueError("invalid account fingerprint")
    if row["last_read_at"] is not None:
        _number(row["last_read_at"])
    readback = row["readback"]
    connected = row["status"] == "CONNECTED_READ_ONLY"
    if connected and (readback is None or fingerprint is None or row["last_read_at"] is None or not approved):
        raise ValueError("connected account requires complete readback")
    if connected and row["platform"] in {"projectx_topstep", "tradovate_readonly"} and fingerprint != row["account_selector"]:
        raise ValueError("connected account selector mismatch")
    if not connected and (readback is not None or row["last_read_at"] is not None):
        raise ValueError("inactive account has inconsistent readback")
    if readback is not None:
        if row["platform"] == "projectx_topstep":
            if not isinstance(readback, dict) or set(readback) != {"balance", "currency", "account_status", "trading_blocked"}:
                raise ValueError("invalid account readback")
            _number(readback["balance"])
            if readback["currency"] is not None or readback["account_status"] != "VISIBLE" or type(readback["trading_blocked"]) is not bool:
                raise ValueError("invalid account readback")
            return
        if row["platform"] == "tradovate_readonly":
            expected = {"net_liquidation", "initial_margin", "maintenance_margin", "open_pnl", "currency", "account_status", "trading_blocked"}
            if not isinstance(readback, dict) or set(readback) != expected or readback["account_status"] != "VISIBLE" or type(readback["trading_blocked"]) is not bool:
                raise ValueError("invalid account readback")
            for key in ("net_liquidation", "initial_margin", "maintenance_margin", "open_pnl"):
                if readback[key] is not None:
                    _number(readback[key])
            if readback["currency"] is not None and (not isinstance(readback["currency"], str) or re.fullmatch(r"[A-Z]{3}", readback["currency"]) is None):
                raise ValueError("invalid account readback")
            return
        if not isinstance(readback, dict) or set(readback) != {"equity", "cash", "currency", "account_status", "trading_blocked"}:
            raise ValueError("invalid account readback")
        _number(readback["equity"])
        _number(readback["cash"])
        if (not isinstance(readback["currency"], str) or re.fullmatch(r"[A-Z]{3}", readback["currency"]) is None
                or readback["account_status"] != "ACTIVE" or type(readback["trading_blocked"]) is not bool):
            raise ValueError("invalid account readback")


def _validate_selector(platform, environment, firm, selector):
    if platform == "projectx_topstep":
        if environment not in {"evaluation", "simulated"} or not isinstance(firm, str) or firm.casefold() != "topstep":
            raise ValueError("Topstep readback supports only explicit simulated or evaluation accounts")
        if not isinstance(selector, str) or re.fullmatch(r"[0-9a-f]{64}", selector) is None:
            raise ValueError("an explicit account fingerprint is required")
    elif platform == "tradovate_readonly":
        if firm.casefold() not in {name.casefold() for name in _TRADOVATE_FIRMS.values()}:
            raise ValueError("Tradovate read-only connection is limited to the six configured prop firms")
        if environment not in {"evaluation", "simulated", "demo", "funded"}:
            raise ValueError("unsupported Tradovate account environment")
        if not isinstance(selector, str) or re.fullmatch(r"[0-9a-f]{64}", selector) is None:
            raise ValueError("an explicit Tradovate account selector is required")
    elif selector is not None:
        raise ValueError("account selector unsupported for this platform")


class _AccountFailure(Exception):
    def __init__(self, status):
        self.status = status


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("invalid numerical evidence")
    try:
        result = float(value)
    except (ValueError, OverflowError):
        raise ValueError("invalid numerical evidence") from None
    if not math.isfinite(result) or abs(result) >= 1e15:
        raise ValueError("invalid numerical evidence")
    return result


def _label(value, limit=200):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError("invalid connection label")
    return value.strip()


def _read(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        details = os.fstat(fd)
        if not stat.S_ISREG(details.st_mode) or details.st_size > _LIMIT:
            raise ValueError("invalid account store")
        if os.name == "posix" and details.st_mode & 0o077:
            raise ValueError("account store permissions are not private")
        with os.fdopen(fd, "rb") as stream:
            fd = None
            raw = stream.read(_LIMIT + 1)
        if len(raw) > _LIMIT:
            raise ValueError("account store byte limit")
        return raw
    finally:
        if fd is not None:
            os.close(fd)


def _write(path, raw):
    temporary = path.with_name(".pending-" + uuid.uuid4().hex)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            fd = None
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if fd is not None:
            os.close(fd)
        temporary.unlink(missing_ok=True)


def _json(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def _transport(method, url, headers, payload):
    allowed = method == "GET" and url == _URL and payload is None
    if method == "POST" and isinstance(payload, dict):
        allowed = (url == _PROJECTX_AUTH and set(payload) == {"userName", "apiKey"}) or (url == _PROJECTX_ACCOUNTS and set(payload) == {"onlyActiveAccounts"} and payload["onlyActiveAccounts"] is True)
        hosts = ("https://demo.tradovateapi.com/", "https://live.tradovateapi.com/")
        if url.startswith(hosts) and url.endswith("/v1/auth/accesstokenrequest"):
            allowed = set(payload) == {"name", "password", "appId", "appVersion", "cid", "sec", "deviceId"}
        elif url.startswith(hosts) and url.endswith("/v1/account/list"):
            allowed = payload is None
        elif url.startswith(hosts) and url.endswith("/v1/cashBalance/getcashbalancesnapshot"):
            allowed = isinstance(payload, dict) and set(payload) == {"accountId"} and type(payload["accountId"]) is int and payload["accountId"] > 0
    if method == "GET" and payload is None and url.startswith(("https://demo.tradovateapi.com/", "https://live.tradovateapi.com/")) and url.endswith("/v1/account/list"):
        allowed = True
    if not allowed:
        raise ValueError("unsupported account operation")
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise ValueError("account redirect blocked")
    request = urllib.request.Request(url, headers=headers, method=method, data=None if payload is None else _json(payload))
    with urllib.request.build_opener(NoRedirect).open(request, timeout=8) as response:
        raw = response.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise ValueError("account response byte limit")
    return json.loads(raw)


class ConnectionManager:
    """Persist private metadata; inject secrets only into fixed official read calls.

    Owner-entered credentials require cryptography and a separately provisioned
    32-byte base64 ICARUS_CONNECTION_STORE_KEY. No master key is written to disk.
    Environment secret references are an alternative, not proof of key presence.
    """
    @staticmethod
    def _validate_posix_account_base(path, *, create_missing=False):
        base = Path(path).absolute()
        components = [base, *base.parents]
        missing = []
        nearest_existing = None
        current_uid = os.geteuid()
        for component in reversed(components):
            try:
                info = component.lstat()
            except FileNotFoundError:
                missing.append(component)
                continue
            except OSError as exc:
                raise ValueError("account store base path is unavailable") from exc
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                raise ValueError("account store base path contains a reparse path")
            if component == base:
                if info.st_uid != current_uid or info.st_mode & 0o022:
                    raise ValueError("account store base directory is not privately owned")
            elif info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX:
                raise ValueError("account store parent is writable by other users")
            if not missing:
                nearest_existing = (component, info)

        if missing and nearest_existing:
            _, info = nearest_existing
            if info.st_uid != current_uid and not info.st_mode & stat.S_ISVTX:
                raise ValueError("account store parent is not owned by the current user")

        if missing and create_missing:
            for component in missing:
                try:
                    # Validate even a concurrent creator's directory with
                    # lstat below before creating any descendant.
                    component.mkdir(mode=0o700, exist_ok=True)
                except OSError as exc:
                    raise ValueError("account store base directory cannot be created safely") from exc
                try:
                    info = component.lstat()
                except OSError as exc:
                    raise ValueError("account store base path changed during creation") from exc
                if (stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode)
                        or info.st_uid != current_uid or info.st_mode & 0o022):
                    raise ValueError("account store base path changed during creation")

    def __init__(self, base_dir, *, env=None, transport=None, clock=None):
        self.root = Path(base_dir).absolute() / ".account_connections"
        self._base_dir = self.root.parent
        self.env = os.environ if env is None else env
        self._allow_current_user_dpapi = env is None
        self.transport = _transport if transport is None else transport
        self.clock = time.time if clock is None else clock
        with _LOCK_GUARD:
            self.lock = _LOCKS.setdefault(str(self.root), threading.RLock())
        self._records = {}
        self._tokens = {}  # Ephemeral sessions only; never persisted or projected.
        self._account_store_created = False
        with self.lock:
            if os.name == "posix":
                # Path.mkdir cannot anchor to a checked directory handle; this
                # rejects static redirection but leaves a same-user rename race.
                self._validate_posix_account_base(self._base_dir, create_missing=True)
            if os.name == "nt":
                self._windows_key_acl(self._base_dir, allow_admin=True)
            if self.root.is_symlink():
                raise ValueError("unsafe account store")
            if self.root.exists():
                root_stat = self.root.stat()
                if (not self.root.is_dir() or (os.name == "posix" and (
                        root_stat.st_uid != os.geteuid() or root_stat.st_mode & 0o077))):
                    raise ValueError("account store directory is not private")
            else:
                try:
                    self.root.mkdir(mode=0o700, parents=True)
                    self._account_store_created = True
                except FileExistsError:
                    # Another process may have won the first-use mkdir race.
                    # Revalidate the resulting managed directory before loading it.
                    self._account_store_created = True
                    if self.root.is_symlink() or not self.root.is_dir():
                        raise ValueError("unsafe account store") from None
                    if os.name == "posix":
                        stat = self.root.stat()
                        if stat.st_uid != os.geteuid() or stat.st_mode & 0o077:
                            raise ValueError("account store directory is not private") from None
            if os.name == "nt":
                self._windows_key_acl(
                    self.root, set_restrictive=self._account_store_created, allow_admin=True,
                )
            self._load()

    def _load(self):
        path = self.root / "connections.json"
        if path.is_symlink():
            raise ValueError("unsafe account store")
        if path.exists():
            try:
                rows = json.loads(_read(path))
                if not isinstance(rows, dict) or len(rows) > 100:
                    raise ValueError("invalid account store")
                for key, row in rows.items():
                    if (not _ID.fullmatch(key) or not isinstance(row, dict) or row.get("id") != key
                            or set(row) != _STORED_FIELDS):
                        raise ValueError("invalid account store")
                    _validate_stored(row)
                self._records = rows
            except (OSError, ValueError, TypeError, RecursionError):
                raise ValueError("account store unavailable") from None

    def _save(self):
        raw = _json(self._records)
        if len(raw) > _LIMIT:
            raise ValueError("account store capacity exceeded")
        _write(self.root / "connections.json", raw)

    def _windows_dpapi_key(self):
        """Load the current-user DPAPI key without racing or replacing established identity."""
        path = self.root / "connection-store.key.dpapi"
        lock_path = path.with_name(path.name + ".lock")
        if lock_path.is_symlink():
            raise ValueError("unsafe encrypted credential key lock")
        self._windows_key_acl(self.root.parent, allow_admin=True)
        self._windows_key_acl(self.root, set_restrictive=self._account_store_created, allow_admin=True)
        self._account_store_created = False
        with self._windows_key_file_lock(lock_path):
            if path.is_symlink():
                raise ValueError("unsafe encrypted credential key")
            if not path.exists() and self._dpapi_key_is_established():
                raise ValueError("established MFFU profile identity key is missing")
            return self._windows_dpapi_key_locked(path)

    @staticmethod
    def _validate_windows_key_sddl(owner_sid, sddl, *, allow_admin=False, owner_ace_matches=None):
        dacl_match = re.search(r"D:(.*?)(?:S:|$)", sddl)
        if not dacl_match or (not allow_admin and not dacl_match.group(1).startswith("P")):
            raise ValueError("Windows user key ACL is not protected from inheritance")
        raw_aces = re.findall(r"\(([^()]*)\)", dacl_match.group(1))
        if not raw_aces:
            raise ValueError("Windows user key ACL has no explicit rules")
        parsed = []
        for index, raw in enumerate(raw_aces):
            fields = raw.split(";")
            if len(fields) != 6 or fields[0] not in {"A", "D"}:
                raise ValueError("Windows user key ACL contains an unsupported ACE")
            # Windows can abbreviate the local administrator as LA. Never grant
            # access by alias or RID alone. Require this specific binary trustee
            # to match the verified file owner on the same descriptor.
            if (fields[0] == "A" and fields[5] == "LA" and sddl.startswith("O:LAD:")
                    and owner_ace_matches is not None and owner_ace_matches(index)):
                fields[5] = owner_sid
            parsed.append(fields)
        if any(fields[0] != "A" for fields in parsed):
            raise ValueError("Windows user key ACL contains an unsupported ACE")
        allowed = [fields for fields in parsed if fields[0] == "A"]
        permitted = {owner_sid, "SY"}
        if allow_admin:
            permitted.add("BA")
        def valid_flags(flags):
            if not flags:
                return True
            if not allow_admin or len(flags) % 2:
                return False
            return all(flags[index:index + 2] in {"OI", "CI", "ID"}
                       for index in range(0, len(flags), 2))
        if (not any(fields[5] == owner_sid and fields[2] == "FA" and valid_flags(fields[1])
                    and not fields[3] and not fields[4] for fields in allowed)
                or any(fields[5] not in permitted or fields[2] != "FA" or not valid_flags(fields[1])
                       or fields[3] or fields[4] for fields in allowed)):
            raise ValueError("Windows user key ACL grants access beyond approved principals")

    @staticmethod
    def _windows_key_acl(path, *, set_restrictive=False, allow_admin=False, file_handle=None):
        import ctypes
        from ctypes import wintypes

        class FILE_ATTRIBUTE_TAG_INFO(ctypes.Structure):
            _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                         ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.GetFileInformationByHandleEx.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel32.GetFileInformationByHandleEx.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                 wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        advapi32.GetTokenInformation.restype = wintypes.BOOL
        advapi32.GetSecurityInfo.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.DWORD,
                                             ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
                                             ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_void_p),
                                             ctypes.POINTER(ctypes.c_void_p)]
        advapi32.GetSecurityInfo.restype = wintypes.DWORD
        advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
        advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
        advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
            ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR),
            ctypes.POINTER(wintypes.DWORD),
        ]
        advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL
        advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD),
        ]
        advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL
        advapi32.GetSecurityDescriptorDacl.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL),
                                                       ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.BOOL)]
        advapi32.GetSecurityDescriptorDacl.restype = wintypes.BOOL
        advapi32.SetSecurityInfo.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.DWORD,
                                             ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        advapi32.SetSecurityInfo.restype = wintypes.DWORD

        advapi32.GetAce.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
        advapi32.GetAce.restype = wintypes.BOOL
        advapi32.IsValidSid.argtypes = [ctypes.c_void_p]
        advapi32.IsValidSid.restype = wintypes.BOOL
        advapi32.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        advapi32.EqualSid.restype = wintypes.BOOL

        def security_snapshot(handle, *, validate):
            owner, dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
            status = advapi32.GetSecurityInfo(handle, 1, 0x5, ctypes.byref(owner), None,
                                              ctypes.byref(dacl), None, ctypes.byref(descriptor))
            if status != 0:
                raise ValueError("Windows user key ACL cannot be read")
            try:
                owner_text, sddl_text, length = wintypes.LPWSTR(), wintypes.LPWSTR(), wintypes.DWORD()
                if not advapi32.ConvertSidToStringSidW(owner, ctypes.byref(owner_text)):
                    raise ValueError("Windows user key owner cannot be read")
                try:
                    if owner_text.value != current_sid:
                        raise ValueError("Windows user key owner does not match current user")
                    if not validate:
                        return

                    def owner_ace_matches(index):
                        ace = ctypes.c_void_p()
                        if not dacl or not advapi32.GetAce(dacl, index, ctypes.byref(ace)) or not ace.value:
                            return False
                        # ACCESS_ALLOWED_ACE has a 4-byte header, 4-byte mask,
                        # then an 8-byte SID prefix and 4 bytes per subauthority.
                        header = ctypes.string_at(ace, 4)
                        size = int.from_bytes(header[2:4], "little")
                        if header[0] != 0 or size < 16:
                            return False
                        sid = ace.value + 8
                        count = ctypes.c_ubyte.from_address(sid + 1).value
                        return (size == 16 + count * 4 and advapi32.IsValidSid(sid)
                                and bool(advapi32.EqualSid(sid, owner)))

                    if not advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW(
                            descriptor, 1, 0x5, ctypes.byref(sddl_text), ctypes.byref(length)):
                        raise ValueError("Windows user key ACL cannot be decoded")
                    try:
                        ConnectionManager._validate_windows_key_sddl(
                            current_sid, sddl_text.value, allow_admin=allow_admin,
                            owner_ace_matches=owner_ace_matches,
                        )
                    finally:
                        kernel32.LocalFree(ctypes.cast(sddl_text, ctypes.c_void_p))
                finally:
                    kernel32.LocalFree(ctypes.cast(owner_text, ctypes.c_void_p))
            finally:
                kernel32.LocalFree(descriptor)

        def current_user_sid():
            token = wintypes.HANDLE()
            if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x8, ctypes.byref(token)):
                raise ValueError("Windows current-user identity cannot be read")
            try:
                needed = wintypes.DWORD()
                advapi32.GetTokenInformation(token, 1, None, 0, ctypes.byref(needed))
                buffer = ctypes.create_string_buffer(needed.value)
                if not advapi32.GetTokenInformation(token, 1, buffer, needed, ctypes.byref(needed)):
                    raise ValueError("Windows current-user identity cannot be read")
                sid_pointer = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
                text, = (wintypes.LPWSTR(),)
                if not advapi32.ConvertSidToStringSidW(sid_pointer, ctypes.byref(text)):
                    raise ValueError("Windows current-user identity cannot be decoded")
                try:
                    return text.value
                finally:
                    kernel32.LocalFree(ctypes.cast(text, ctypes.c_void_p))
            finally:
                kernel32.CloseHandle(token)

        full_path = Path(path).absolute()
        current_sid = current_user_sid()
        for component in reversed((full_path, *full_path.parents)):
            if not os.path.lexists(component):
                continue
            borrowed_handle = component == full_path and file_handle is not None
            if borrowed_handle:
                handle = file_handle
            else:
                desired_access = (0x00020000 | (0x00040000 if set_restrictive else 0)
                                  if component == full_path else 0)
                handle = kernel32.CreateFileW(str(component), desired_access,
                                              0x1 | 0x2 | 0x4, None, 3,
                                              0x00200000 | 0x02000000, None)
                if handle == wintypes.HANDLE(-1).value:
                    location = "target" if component == full_path else "ancestor"
                    raise ValueError(
                        f"Windows user key {location} cannot be opened safely (Win32 {ctypes.get_last_error()})"
                    )
            try:
                tag = FILE_ATTRIBUTE_TAG_INFO()
                if not kernel32.GetFileInformationByHandleEx(handle, 9, ctypes.byref(tag), ctypes.sizeof(tag)):
                    raise ValueError("Windows user key path attributes cannot be read")
                if tag.FileAttributes & 0x400:
                    raise ValueError("Windows user key path contains a reparse point")
                if component != full_path:
                    continue
                security_snapshot(handle, validate=not set_restrictive)
                if set_restrictive:
                    target_sddl = f"D:P(A;;FA;;;{current_sid})(A;;FA;;;SY)"
                    descriptor = ctypes.c_void_p()
                    length = wintypes.DWORD()
                    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
                            target_sddl, 1, ctypes.byref(descriptor), ctypes.byref(length)):
                        raise ValueError("Windows user key ACL descriptor cannot be created")
                    try:
                        present, target_dacl, defaulted = wintypes.BOOL(), ctypes.c_void_p(), wintypes.BOOL()
                        if not advapi32.GetSecurityDescriptorDacl(descriptor, ctypes.byref(present),
                                                                 ctypes.byref(target_dacl), ctypes.byref(defaulted)) or not present.value:
                            raise ValueError("Windows user key ACL descriptor is invalid")
                        status = advapi32.SetSecurityInfo(handle, 1, 0x80000004, None, None, target_dacl, None)
                        if status != 0:
                            raise ValueError("Windows user key ACL could not be restricted")
                    finally:
                        kernel32.LocalFree(descriptor)
                    security_snapshot(handle, validate=True)
            finally:
                if not borrowed_handle:
                    kernel32.CloseHandle(handle)

    @classmethod
    @contextmanager
    def _windows_key_file_lock(cls, lock_path):
        import ctypes
        from ctypes import wintypes
        import msvcrt
        path = Path(lock_path).absolute()
        # OPEN_REPARSE_POINT and the held file handle pin the lock target. The
        # ancestor check and CreateFileW are pathname-based, so a concurrent
        # same-user ancestor replacement between them remains outside this guard.
        cls._windows_key_acl(path.parent, allow_admin=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                         ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        invalid_handle = wintypes.HANDLE(-1).value
        flags = 0x00200000 | 0x02000000  # OPEN_REPARSE_POINT and backup semantics.
        access = 0x80000000 | 0x40000000 | 0x00020000 | 0x00040000  # read/write + READ_CONTROL/WRITE_DAC.
        created = False
        handle = kernel32.CreateFileW(str(path), access, 0x1 | 0x2, None, 1, flags, None)
        if handle == invalid_handle:
            error = ctypes.get_last_error()
            if error not in {80, 183}:
                raise ValueError(f"Windows key lock cannot be created safely (Win32 {error})")
            handle = kernel32.CreateFileW(str(path), access, 0x1 | 0x2, None, 3, flags, None)
            if handle == invalid_handle:
                raise ValueError(f"Windows key lock cannot be opened safely (Win32 {ctypes.get_last_error()})")
        else:
            created = True
        try:
            fd = msvcrt.open_osfhandle(int(handle), os.O_RDWR | getattr(os, "O_BINARY", 0))
        except Exception:
            kernel32.CloseHandle(handle)
            raise
        handle = invalid_handle
        try:
            if created:
                cls._windows_key_acl(path, set_restrictive=True, file_handle=msvcrt.get_osfhandle(fd))
            else:
                deadline = time.monotonic() + 3.0
                while True:
                    try:
                        cls._windows_key_acl(path, file_handle=msvcrt.get_osfhandle(fd))
                        break
                    except ValueError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.05)
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"\0")
                os.fsync(fd)
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        finally:
            os.close(fd)
            if handle != invalid_handle:
                kernel32.CloseHandle(handle)

    def _mffu_profile_key_is_established(self):
        path = self.root.parent / "mffu-lifecycle-readback.sqlite3"
        sidecars = [Path(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")]
        existing_sidecars = [sidecar for sidecar in sidecars if os.path.lexists(sidecar)]
        if not os.path.lexists(path):
            if existing_sidecars:
                try:
                    for sidecar in existing_sidecars:
                        if os.name == "nt":
                            self._windows_key_acl(sidecar)
                        else:
                            self._validate_posix_private_file(sidecar)
                except ValueError as exc:
                    raise ValueError("orphaned MFFU profile identity sidecar is unsafe") from exc
                raise ValueError("orphaned MFFU profile identity sidecar")
            return False
        try:
            if os.name == "nt":
                self._windows_key_acl(path)
            else:
                self._validate_posix_private_file(path)
            for sidecar in existing_sidecars:
                if os.name == "nt":
                    self._windows_key_acl(sidecar)
                else:
                    self._validate_posix_private_file(sidecar)
            with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.5) as db:
                tables = {row[0] for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )}
                if "profile_key_state" in tables:
                    return True
                # A pre-v2 readback database can have durable history before it
                # acquired the profile-key marker. Do not mistake that database
                # for clean first use after its DPAPI key and provision markers
                # have all been lost.
                for table in ("receipts", "receipt_profiles"):
                    if table in tables and db.execute(
                        f"SELECT 1 FROM {table} LIMIT 1"
                    ).fetchone() is not None:
                        return True
                return False
        except sqlite3.Error:
            raise ValueError("MFFU profile identity key state is unreadable") from None

    @staticmethod
    def _validate_posix_private_file(path):
        try:
            info = Path(path).lstat()
        except OSError as exc:
            raise ValueError("MFFU profile identity storage is unavailable") from exc
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077):
            raise ValueError("MFFU profile identity storage is not private")

    def _mffu_command_history_is_established(self):
        """Probe the server's journal without creating it or running migrations."""
        from .mffu_command_journal import MffuCommandJournal
        from .mffu_readback_journal import ReadbackStorageError

        path = self.root.parent / "audit" / "mffu_bridge.sqlite3"
        try:
            try:
                path.parent.lstat()
            except FileNotFoundError:
                return False
            MffuCommandJournal._validate_parent(path.parent)
            wal, shm, rollback = (Path(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal"))
            try:
                before = path.lstat()
            except FileNotFoundError:
                if any(os.path.lexists(p) for p in (wal, shm, rollback)):
                    raise ValueError("orphaned MFFU command journal sidecar")
                return False
            MffuCommandJournal._validate_storage(path)
            # With an open writer, SQLite must include committed WAL frames.
            # For a closed, checkpointed journal avoid creating WAL/SHM files
            # just to inspect it. Never infer clean first use from a partial set.
            has_wal = os.path.lexists(wal)
            if os.path.lexists(rollback) or has_wal != os.path.lexists(shm):
                raise ValueError("MFFU command journal recovery is required")
            uri = path.as_uri() + ("?mode=ro" if has_wal else "?mode=ro&immutable=1")
            with closing(sqlite3.connect(uri, uri=True, timeout=0.5)) as db:
                marker = db.execute(
                    "SELECT value FROM mffu_meta WHERE key=?",
                    (MffuCommandJournal._PROFILE_HISTORY_META_KEY,),
                ).fetchone()
                # The cutover marker does not change when v2 facts arrive.
                if marker != (MffuCommandJournal._PROFILE_HISTORY_CLEAR,):
                    return True
                if any(db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                       for table in MffuCommandJournal._SESSION_HISTORY_TABLES):
                    return True
            if not has_wal:
                after = path.lstat()
                if (not os.path.samestat(before, after) or before.st_size != after.st_size
                        or before.st_mtime_ns != after.st_mtime_ns
                        or any(os.path.lexists(p) for p in (wal, shm, rollback))):
                    raise ValueError("MFFU command journal changed during key recovery")
            return False
        except (OSError, sqlite3.Error, ReadbackStorageError) as exc:
            raise ValueError("MFFU command history is unavailable") from exc

    def _dpapi_key_is_established(self):
        for marker in self._dpapi_key_provision_markers():
            if marker.is_symlink():
                raise ValueError("unsafe encrypted credential key marker")
            if marker.exists():
                return True
        if any(isinstance(row, dict) and row.get("secret_ref") for row in self._records.values()):
            return True
        return self._mffu_profile_key_is_established() or self._mffu_command_history_is_established()

    def _ensure_dpapi_key_provisioned(self, path, protected):
        root_id = hashlib.sha256(os.path.normcase(str(self.root.absolute())).encode("utf-8")).hexdigest()
        expected = ("v1:" + root_id + ":" + hashlib.sha256(protected).hexdigest() + "\n").encode("ascii")
        for marker in self._dpapi_key_provision_markers():
            if marker.is_symlink():
                raise ValueError("unsafe encrypted credential key marker")
            if marker.exists():
                self._windows_key_acl(marker)
                if _read(marker) != expected:
                    raise ValueError("Windows user key does not match its provisioned marker")
            elif self._publish_windows_dpapi_blob(marker, expected) != expected:
                raise ValueError("Windows user key provisioned marker conflicts")

    def _dpapi_key_provision_markers(self):
        key_path = self.root / "connection-store.key.dpapi"
        return (
            key_path.with_name(key_path.name + ".provisioned"),
            self.root.parent / ".account_connections.dpapi-provisioned",
        )

    def _publish_windows_dpapi_blob(self, path, protected):
        temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
            try:
                self._windows_key_acl(temporary, set_restrictive=True)
            except Exception:
                os.close(fd)
                raise
            with os.fdopen(fd, "wb") as stream:
                stream.write(protected)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.rename(temporary, path)
                return protected
            except FileExistsError:
                self._windows_key_acl(path)
                return _read(path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def _windows_dpapi_key_locked(self, path):
        """Create or load the AES key wrapped to the current Windows user by DPAPI."""
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        crypt32.CryptProtectData.argtypes = [ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(DATA_BLOB),
                                             ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        crypt32.CryptProtectData.restype = wintypes.BOOL
        crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR),
                                               ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                                               wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p

        def blob(raw):
            buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            return DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))), buf

        entropy_blob, entropy_buf = blob(b"ICARUS_CONNECTION_STORE_KEY_V1")
        if path.exists():
            self._windows_key_acl(path)
            protected = _read(path)
        else:
            key = os.urandom(32)
            in_blob, in_buf = blob(key)
            out_blob = DATA_BLOB()
            if not crypt32.CryptProtectData(ctypes.byref(in_blob), "ICARUS connection store key",
                    ctypes.byref(entropy_blob), None, None, 0, ctypes.byref(out_blob)):
                raise ValueError("Windows user encryption unavailable")
            try:
                protected = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            finally:
                kernel32.LocalFree(out_blob.pbData)
            try:
                protected = self._publish_windows_dpapi_blob(path, protected)
            except FileExistsError:
                self._windows_key_acl(path)
                protected = _read(path)
        self._ensure_dpapi_key_provisioned(path, protected)
        in_blob, in_buf = blob(protected)
        out_blob, description = DATA_BLOB(), wintypes.LPWSTR()
        if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), ctypes.byref(description),
                ctypes.byref(entropy_blob), None, None, 0, ctypes.byref(out_blob)):
            raise ValueError("Windows user key cannot be decrypted in this account")
        try:
            key = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(out_blob.pbData)
            if description:
                kernel32.LocalFree(description)
        if len(key) != 32:
            raise ValueError("invalid Windows-protected credential key")
        return key

    def mffu_profile_binding_key(self):
        """Derive the stable MFFU profile-binding key from current-user DPAPI state."""
        try:
            master = self._windows_dpapi_key()
        except (OSError, ValueError, TypeError, AttributeError):
            raise ValueError("MFFU profile identity key is unavailable") from None
        if not isinstance(master, bytes) or len(master) != 32:
            raise ValueError("MFFU profile identity key is unavailable")
        return hmac.new(master, b"ICARUS:MFFU:PROFILE_BINDING:V2", hashlib.sha256).digest()

    def _cipher(self):
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            encoded = self.env.get("ICARUS_CONNECTION_STORE_KEY", "")
            if encoded:
                key = base64.b64decode(encoded, validate=True)
            elif os.name == "nt" and self._allow_current_user_dpapi:
                key = self._windows_dpapi_key()
            else:
                raise ValueError()
            if len(key) != 32:
                raise ValueError()
            return AESGCM(key)
        except (ImportError, ValueError, TypeError, OSError, AttributeError):
            raise ValueError("encrypted credential store requires a provisioned key or current-user DPAPI") from None

    def _public(self, row):
        result = copy.deepcopy(row)
        result.pop("secret_ref", None)
        now = _number(self.clock())
        if result["status"] == "CONNECTED_READ_ONLY":
            age = now - result.get("last_read_at", 0)
            if age < 0 or age > 60:
                result["status"] = "STALE_READBACK"
        result.update(execution_authorized=False, production_decision_authorized=False,
                      new_intents_blocked=True, policy_status="UNVERIFIED")
        return result

    def snapshot(self):
        with self.lock:
            self._load()
            rules = json.loads(Path(__file__).with_name("propfirm-rules.json").read_text(encoding="utf-8"))
            return {"schema_version": "icarus.account-connections/1", "read_only": True,
                    "execution_authorized": False,
                    "connections": [self._public(self._records[key]) for key in sorted(self._records)],
                    "dashboard_status": [{"firm": row["firm"], "firm_label_source": "OWNER_SELECTED", "program": row["program"], "status": "CONNECTED_READ_ONLY", "last_read_at": row["last_read_at"], "execution_authorized": False, "account_firm_verified": False}
                        for row in self._records.values() if row["status"] == "CONNECTED_READ_ONLY" and 0 <= _number(self.clock()) - row.get("last_read_at", 0) <= 60],
                    "firms": rules.get("firms", []),
                    "topstep_configuration_phase": "LATER",
                    "platforms": [{"id": "manual_inventory", "implementation_status": "LOCAL_RECORDS_ONLY", "capabilities": ["LOCAL_ACCOUNT_INVENTORY"], "remote_connection": False, "local_cost_usd": 0},
                        {"id": "alpaca_paper", "environments": ["paper"],
                        "capabilities": ["ACCOUNT_READ"], "markets": ["equities"],
                        "implementation_status": "CODED_MOCK_TESTED", "credential_refs": _REFS["alpaca_paper"]},
                        {"id": "projectx_topstep", "configuration_phase": "LATER", "environments": ["evaluation", "simulated"],
                         "implementation_status": "CODED_MOCK_TESTED", "capabilities": ["AUTHENTICATE", "ACCOUNT_READ"],
                         "credential_refs": _REFS["projectx_topstep"], "explicit_account_selector_required": True,
                         "access_cost": "EXISTING_SUBSCRIPTION_REQUIRED_NO_ENROLLMENT",
                         "restrictions": ["Read-only monitoring", "No remote order operations", "No live funded API", "No purchase or subscription enrollment"]},
                        {"id": "rithmic", "implementation_status": "UNSUPPORTED"},
                        {"id": "tradovate_readonly", "implementation_status": "CODED_UNVERIFIED_LIVE_ACCESS", "environments": ["demo", "simulated", "evaluation", "funded"], "capabilities": ["AUTHENTICATE", "ACCOUNT_LIST", "ACCOUNT_MARGIN_READ"], "markets": ["futures"], "supported_firms": list(_TRADOVATE_FIRMS.values()), "credential_refs": _REFS["tradovate_readonly"], "explicit_account_selector_required": True, "restrictions": ["Read-only account and margin snapshots", "No order operations", "Tradovate API entitlement and firm permission required", "No per-contract eligibility is inferred"]},
                        {"id": "tradovate", "implementation_status": "UNSUPPORTED"},
                        {"id": "ibkr", "implementation_status": "UNSUPPORTED"}],
                    "credential_entry": {"encrypted_local_store_available": self._store_available(),
                        "environment_references_supported": True, "plaintext_persistence": False},
                    "rules": rules["policies"]}

    def _store_available(self):
        try:
            self._cipher()
            return True
        except ValueError:
            return False

    def upsert(self, body):
        if not isinstance(body, dict) or set(body) - _FIELDS:
            raise ValueError("unsupported connection fields")
        identity = body.get("id")
        if not isinstance(identity, str) or not _ID.fullmatch(identity):
            raise ValueError("invalid connection identifier")
        platform = _label(body.get("platform"), 64)
        environment = _label(body.get("environment"), 32)
        if environment not in {"paper", "simulated", "evaluation", "funded", "demo"}:
            raise ValueError("live account connection is disabled")
        if platform == "alpaca_paper" and environment != "paper":
            raise ValueError("Alpaca connection supports paper only")
        refs = body.get("credential_refs", {})
        credentials = body.get("credentials")
        approved = _REFS.get(platform, {})
        if not isinstance(refs, dict) or any(approved.get(k) != v for k, v in refs.items()):
            raise ValueError("unapproved credential reference")
        if credentials is not None:
            if refs or not approved or not isinstance(credentials, dict) or set(credentials) != set(approved):
                raise ValueError("invalid owner credential entry")
            for value in credentials.values():
                _label(value, 4096)
            cipher = self._cipher()
        config = {"id": identity, "alias": _label(body.get("alias", identity)), "platform": platform,
                  "environment": environment, "firm": _label(body.get("firm", "unassigned"), 100),
                  "program": _label(body.get("program", "unassigned"), 100), "credential_refs": refs,
                  "account_selector": body.get("account_selector")}
        _validate_selector(platform, environment, config["firm"], config["account_selector"])
        with self.lock:
            self._load()
            prior_records = copy.deepcopy(self._records)
            old = self._records.get(identity)
            if old and credentials is None and all(old.get(k) == v for k, v in config.items()):
                return self._public(old)
            if not old and len(self._records) >= 100:
                raise ValueError("account record limit reached")
            row = dict(config, revision=(old or {}).get("revision", 0) + 1,
                       status="INVENTORY_ONLY" if platform == "manual_inventory" else "CONFIGURED" if platform in _REFS else "UNSUPPORTED", readback=None,
                       account_fingerprint=(old or {}).get("account_fingerprint"), last_read_at=None,
                       secret_ref=(old or {}).get("secret_ref") if not refs and (old or {}).get("platform") == platform else None)
            secret_path = None
            try:
                if credentials is not None:
                    nonce = os.urandom(12)
                    encrypted = nonce + cipher.encrypt(nonce, _json(credentials), identity.encode())
                    # A new immutable blob precedes the atomic metadata commit.
                    # An interrupted rotation can leave an orphan, but never
                    # changes bytes referenced by the previous committed record.
                    secret_ref = identity + "." + uuid.uuid4().hex + ".enc"
                    secret_path = self.root / secret_ref
                    fd = os.open(secret_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(encrypted)
                        stream.flush()
                        os.fsync(stream.fileno())
                    row["secret_ref"] = secret_ref
                self._records[identity] = row
                self._save()
                self._tokens.pop(identity, None)
            except Exception:
                self._records = prior_records
                if secret_path is not None:
                    secret_path.unlink(missing_ok=True)
                raise
            return self._public(row)

    def _projectx_read(self, row, credentials):
        now = _number(self.clock())
        cached = self._tokens.get(row["id"])
        # Bind sessions to the exact resolved credential pair, including changes
        # behind stable environment references. The digest stays in memory only.
        credential_digest = hashlib.sha256(_json(credentials)).hexdigest()
        def successful(response):
            if not isinstance(response, dict):
                raise ValueError("invalid account response")
            code = response.get("errorCode")
            if response.get("success") is not True or type(code) is not int or code != 0:
                self._tokens.pop(row["id"], None)
                status = {3: "AUTHENTICATION_FAILED", 7: "AGREEMENTS_REQUIRED", 9: "SUBSCRIPTION_REQUIRED", 10: "API_ACCESS_DISABLED"}.get(code, "READBACK_FAILED")
                raise _AccountFailure(status)
            return response
        if (cached is None or cached[0] != row["revision"] or cached[3] != credential_digest
                or not 0 <= cached[2] - now - 60 <= 86400):
            self._tokens.pop(row["id"], None)
            response = successful(self.transport("POST", _PROJECTX_AUTH,
                {"Accept": "application/json", "Content-Type": "application/json"},
                {"userName": credentials["username"], "apiKey": credentials["api_key"]}))
            token = _label(response.get("token"), 16384)
            cached = (row["revision"], token, now + 86400, credential_digest)
            self._tokens[row["id"]] = cached
        response = successful(self.transport("POST", _PROJECTX_ACCOUNTS,
            {"Accept": "application/json", "Content-Type": "application/json", "Authorization": "Bearer " + cached[1]},
            {"onlyActiveAccounts": True}))
        accounts = response.get("accounts")
        if not isinstance(accounts, list) or len(accounts) > 1000:
            raise ValueError("invalid account list")
        matches = []
        for account in accounts:
            if not isinstance(account, dict) or type(account.get("id")) is not int or account["id"] <= 0:
                raise ValueError("invalid account identity")
            fingerprint = hashlib.sha256(("projectx_topstep:" + str(account["id"])).encode()).hexdigest()
            if fingerprint == row["account_selector"]:
                matches.append(account)
        if len(matches) != 1 or matches[0].get("isVisible") is not True or type(matches[0].get("canTrade")) is not bool:
            raise ValueError("explicit account unavailable or ambiguous")
        account = matches[0]
        return row["account_selector"], {"balance": _number(account.get("balance")), "currency": None,
            "account_status": "VISIBLE", "trading_blocked": not account["canTrade"]}

    def _tradovate_read(self, row, credentials):
        now = _number(self.clock())
        cached = self._tokens.get(row["id"])
        digest = hashlib.sha256(_json(credentials)).hexdigest()
        host = "https://live.tradovateapi.com" if row["environment"] == "funded" else "https://demo.tradovateapi.com"
        if cached is None or cached[0] != row["revision"] or cached[3] != digest or not 0 <= cached[2] - now <= 3000:
            self._tokens.pop(row["id"], None)
            payload = {"name": credentials["username"], "password": credentials["password"],
                       "appId": credentials["app_id"], "appVersion": credentials["app_version"],
                       "cid": credentials["cid"], "sec": credentials["sec"], "deviceId": credentials["device_id"]}
            response = self.transport("POST", host + "/v1/auth/accesstokenrequest",
                {"Accept": "application/json", "Content-Type": "application/json"}, payload)
            if not isinstance(response, dict) or not isinstance(response.get("accessToken"), str) or not response["accessToken"]:
                raise _AccountFailure("AUTHENTICATION_FAILED")
            cached = (row["revision"], response["accessToken"], now + 3000, digest)
            self._tokens[row["id"]] = cached
        headers = {"Accept": "application/json", "Authorization": "Bearer " + cached[1]}
        accounts = self.transport("GET", host + "/v1/account/list", headers, None)
        if not isinstance(accounts, list) or len(accounts) > 2000:
            raise ValueError("invalid Tradovate account list")
        firm_id = next((key for key, name in _TRADOVATE_FIRMS.items() if name.casefold() == row["firm"].casefold()), None)
        if firm_id is None:
            raise ValueError("unsupported prop firm")
        matches = []
        for account in accounts:
            if not isinstance(account, dict) or type(account.get("id")) is not int or account["id"] <= 0:
                raise ValueError("invalid Tradovate account identity")
            fp = hashlib.sha256(("tradovate_readonly:" + firm_id + ":" + str(account["id"])).encode()).hexdigest()
            if fp == row["account_selector"]:
                matches.append((account, fp))
        if len(matches) != 1:
            raise ValueError("explicit Tradovate account unavailable or ambiguous")
        account, fingerprint = matches[0]
        if account.get("active") is False:
            raise ValueError("Tradovate account is inactive")
        balance = self.transport("POST", host + "/v1/cashBalance/getcashbalancesnapshot",
            {**headers, "Content-Type": "application/json"}, {"accountId": account["id"]})
        if not isinstance(balance, dict):
            raise ValueError("invalid Tradovate margin snapshot")
        def optional_number(key):
            value = balance.get(key)
            return None if value is None else _number(value)
        readback = {"net_liquidation": optional_number("netLiq"),
                    "initial_margin": optional_number("initialMargin"),
                    "maintenance_margin": optional_number("maintenanceMargin"),
                    "open_pnl": optional_number("openPnL"),
                    "currency": balance.get("currency") if isinstance(balance.get("currency"), str) else None,
                    "account_status": "VISIBLE", "trading_blocked": True}
        if not any(readback[key] is not None for key in ("net_liquidation", "initial_margin", "maintenance_margin")):
            raise ValueError("Tradovate margin fields unavailable")
        return fingerprint, readback

    def _credentials(self, row):
        approved = _REFS[row["platform"]]
        if row.get("secret_ref"):
            raw = _read(self.root / row["secret_ref"])
            values = json.loads(self._cipher().decrypt(raw[:12], raw[12:], row["id"].encode()))
        else:
            values = {key: self.env.get(row["credential_refs"].get(key, ""), "") for key in approved}
        if not isinstance(values, dict) or set(values) != set(approved):
            raise ValueError("missing account credentials")
        for value in values.values():
            _label(value, 4096)
        return values

    def connect(self, connection_id):
        if not isinstance(connection_id, str) or not _ID.fullmatch(connection_id):
            raise ValueError("invalid connection identifier")
        with self.lock:
            self._load()
            if connection_id not in self._records:
                raise KeyError(connection_id)
            row = self._records[connection_id]
            row["readback"] = None
            row["last_read_at"] = None
            if row["platform"] not in _REFS:
                row["status"] = "INVENTORY_ONLY" if row["platform"] == "manual_inventory" else "UNSUPPORTED"
            else:
                try:
                    credentials = self._credentials(row)
                except Exception:
                    self._tokens.pop(row["id"], None)
                    row["status"] = "MISSING_CREDENTIALS"
                else:
                    try:
                        if row["platform"] == "projectx_topstep":
                            fingerprint, readback = self._projectx_read(row, credentials)
                        elif row["platform"] == "tradovate_readonly":
                            fingerprint, readback = self._tradovate_read(row, credentials)
                        else:
                            response = self.transport("GET", _URL, {"Accept": "application/json",
                                "APCA-API-KEY-ID": credentials["api_key"],
                                "APCA-API-SECRET-KEY": credentials["secret_key"]}, None)
                            if not isinstance(response, dict) or response.get("status") != "ACTIVE":
                                raise ValueError("account not active")
                            identity = _label(response.get("id"), 200)
                            currency = response.get("currency")
                            if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
                                raise ValueError("invalid currency")
                            fingerprint = hashlib.sha256((row["platform"] + ":" + identity).encode()).hexdigest()
                            readback = {"equity": _number(response.get("equity")), "cash": _number(response.get("cash")),
                                        "currency": currency, "account_status": "ACTIVE",
                                        "trading_blocked": response.get("trading_blocked") is True}
                        if row.get("account_fingerprint") not in (None, fingerprint):
                            row["status"] = "ACCOUNT_IDENTITY_MISMATCH"
                        elif any(other["id"] != row["id"] and other.get("account_fingerprint") == fingerprint
                                 for other in self._records.values()):
                            row["status"] = "DUPLICATE_ACCOUNT"
                        else:
                            row.update(account_fingerprint=fingerprint, readback=readback,
                                       last_read_at=_number(self.clock()), status="CONNECTED_READ_ONLY")
                    except _AccountFailure as failure:
                        row["status"] = failure.status
                    except Exception:
                        self._tokens.pop(row["id"], None)
                        row["status"] = "READBACK_FAILED"
            self._save()
            return self._public(row)


def evaluate_rules(policy, state, intent, *, now=None):
    """Evaluate a complete explicit policy; never authorize broker execution.

    This generic checker does not verify FAQ source text. Bundled firm profiles
    remain UNVERIFIED until every clause has a source-backed implementation.
    """
    blockers = []
    result = {"new_intent_allowed": False, "execution_authorized": False, "blockers": blockers}
    try:
        now = _number(time.time() if now is None else now)
        if not isinstance(policy, dict) or policy.get("status") != "VERIFIED":
            blockers.append("UNVERIFIED_POLICY")
            return result
        if (policy.get("faq_coverage_complete") is not True or policy.get("unknown_clauses") != []
                or policy.get("unsupported_clauses") != [] or not isinstance(policy.get("sources"), list)
                or not policy["sources"] or not all(isinstance(v, str) and v.startswith("https://") for v in policy["sources"])):
            blockers.append("INCOMPLETE_FAQ_COVERAGE")
        verified, expires = _number(policy["verified_at"]), _number(policy["expires_at"])
        if not verified <= now <= expires or expires - verified > 7 * 86400:
            blockers.append("STALE_POLICY")
        if policy["loss_basis"] != "realized_plus_unrealized_after_fees" or policy["drawdown_basis"] != "intraday_high_water_equity" or policy["quantity_basis"] != "weighted_contracts":
            blockers.append("UNSUPPORTED_RULE_SEMANTICS")
        account = policy["connection_id"]
        if not account or state.get("connection_id") != account or intent.get("connection_id") != account:
            blockers.append("ACCOUNT_SCOPE_MISMATCH")
        observed = _number(state["observed_at"])
        if not 0 <= now - observed <= 60:
            blockers.append("STALE_ACCOUNT_STATE")
        fields = {key: _number(state[key]) for key in ("daily_realized", "unrealized", "fees", "equity", "high_water_equity", "best_day_profit", "total_profit")}
        if fields["fees"] < 0 or fields["high_water_equity"] < fields["equity"] or fields["best_day_profit"] < 0 or fields["total_profit"] < fields["best_day_profit"]:
            raise ValueError("invalid account state")
        daily_limit, drawdown_limit, maximum = (_number(policy[k]) for k in ("daily_loss_limit", "drawdown_limit", "max_contracts"))
        if min(daily_limit, drawdown_limit, maximum) <= 0:
            raise ValueError("invalid risk limits")
        if -(fields["daily_realized"] + fields["unrealized"] - fields["fees"]) >= daily_limit:
            blockers.append("DAILY_LOSS_LIMIT")
        if fields["high_water_equity"] - fields["equity"] >= drawdown_limit:
            blockers.append("DRAWDOWN_LIMIT")
        assets, weights = policy["allowed_assets"], policy["contract_weights"]
        if not isinstance(assets, list) or not assets or len(assets) != len(set(assets)) or not isinstance(weights, dict) or set(weights) != set(assets):
            raise ValueError("invalid instrument policy")
        weights = {key: _number(value) for key, value in weights.items()}
        if any(value <= 0 for value in weights.values()):
            raise ValueError("invalid contract weights")
        symbol, quantity = intent["symbol"], _number(intent["quantity"])
        positions = state["positions"]
        if not isinstance(positions, dict) or any(key not in weights for key in positions) or quantity == 0 or not quantity.is_integer():
            raise ValueError("unknown position or quantity")
        if any(not _number(value).is_integer() for value in positions.values()):
            raise ValueError("fractional contract position")
        if symbol not in assets:
            blockers.append("ASSET_NOT_ALLOWED")
        else:
            gross = sum(abs(_number(value)) * weights[key] for key, value in positions.items())
            if gross + abs(quantity) * weights[symbol] > maximum:
                blockers.append("MAX_CONTRACTS")
        local = datetime.fromtimestamp(now, ZoneInfo(policy["session_timezone"]))
        def minute(value):
            if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
                raise ValueError("invalid session")
            h, m = map(int, value.split(":"))
            return h * 60 + m
        start, end = minute(policy["session_start"]), minute(policy["session_end"])
        weekdays = policy["session_weekdays"]
        if not isinstance(weekdays, list) or not weekdays or any(type(v) is not int or not 0 <= v <= 6 for v in weekdays) or start == end:
            raise ValueError("invalid session")
        current = local.hour * 60 + local.minute
        day = local.weekday()
        in_session = day in weekdays and start <= current < end if start < end else ((day in weekdays and current >= start) or ((day - 1) % 7 in weekdays and current < end))
        if not in_session:
            blockers.append("SESSION_RESTRICTION")
        before, after = _number(policy["news_before_seconds"]), _number(policy["news_after_seconds"])
        if before < 0 or after < 0:
            raise ValueError("invalid news policy")
        if _number(state["news_coverage_from"]) > now - after or _number(state["news_coverage_until"]) < now + before:
            blockers.append("UNKNOWN_NEWS_COVERAGE")
        events = state["news_events"]
        if not isinstance(events, list) or len(events) > 10000:
            raise ValueError("invalid news state")
        if any(_number(event) - before <= now <= _number(event) + after for event in events):
            blockers.append("NEWS_RESTRICTION")
        ratio = _number(policy["consistency_max_ratio"])
        if not 0 < ratio <= 1:
            raise ValueError("invalid consistency policy")
        if fields["total_profit"] > 0 and fields["best_day_profit"] / fields["total_profit"] > ratio:
            blockers.append("CONSISTENCY_LIMIT")
        result["new_intent_allowed"] = not blockers
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        blockers.append("INVALID_ACCOUNT_STATE")
    return result
