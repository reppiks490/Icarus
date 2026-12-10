"""Bounded descriptor/handle-safe registered artifacts; no database or worker startup."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import hashlib
import ntpath
import os
from pathlib import Path
import stat
from typing import Any, Mapping

from .aura_source_contracts import normalize_registration, relative_path as _relative_path, sha256

MAX_DATASET_BYTES = 2_097_152
MAX_PROVENANCE_BYTES = 65_536
MAX_ARTIFACT_BYTES = 16_777_216


def _limit(value, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError("artifact byte bound must be a positive integer within the hard bound")
    return value


class _WindowsDatasetHandles:
    """Read relative to native directory handles, without following reparses.

    NtCreateFile's RootDirectory accepts a handle from an earlier NtCreateFile
    call. Each child name here is one component, not another absolute path.
    See https://learn.microsoft.com/windows/win32/api/winternl/nf-winternl-ntcreatefile
    and https://learn.microsoft.com/windows/win32/api/winbase/ns-winbase-file_id_info.
    """

    def __init__(self):
        import ctypes
        self.ctypes = ctypes
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.nt = ctypes.WinDLL("ntdll", use_last_error=True)

        class UnicodeString(ctypes.Structure):
            _fields_ = [("Length", ctypes.c_uint16), ("MaximumLength", ctypes.c_uint16),
                        ("Buffer", ctypes.c_void_p)]
        class ObjectAttributes(ctypes.Structure):
            _fields_ = [("Length", ctypes.c_uint32), ("RootDirectory", ctypes.c_void_p),
                        ("ObjectName", ctypes.POINTER(UnicodeString)), ("Attributes", ctypes.c_uint32),
                        ("SecurityDescriptor", ctypes.c_void_p), ("SecurityQualityOfService", ctypes.c_void_p)]
        class StatusUnion(ctypes.Union):
            _fields_ = [("Status", ctypes.c_int32), ("Pointer", ctypes.c_void_p)]
        class IoStatusBlock(ctypes.Structure):
            _fields_ = [("Status", StatusUnion), ("Information", ctypes.c_size_t)]
        class FileIdInfo(ctypes.Structure):
            _fields_ = [("VolumeSerialNumber", ctypes.c_uint64), ("FileId", ctypes.c_ubyte * 16)]
        class FileAttributeTagInfo(ctypes.Structure):
            _fields_ = [("FileAttributes", ctypes.c_uint32), ("ReparseTag", ctypes.c_uint32)]
        self.UnicodeString, self.ObjectAttributes = UnicodeString, ObjectAttributes
        self.IoStatusBlock, self.FileIdInfo = IoStatusBlock, FileIdInfo
        self.FileAttributeTagInfo = FileAttributeTagInfo
        self.nt.NtCreateFile.argtypes = [
            ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32, ctypes.POINTER(ObjectAttributes),
            ctypes.POINTER(IoStatusBlock), ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
        ]
        self.nt.NtCreateFile.restype = ctypes.c_int32
        self.nt.RtlNtStatusToDosError.argtypes = [ctypes.c_int32]
        self.nt.RtlNtStatusToDosError.restype = ctypes.c_uint32
        self.kernel.GetFileInformationByHandleEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        self.kernel.GetFileInformationByHandleEx.restype = ctypes.c_int
        self.kernel.GetFileType.argtypes = [ctypes.c_void_p]
        self.kernel.GetFileType.restype = ctypes.c_uint32
        self.kernel.GetFinalPathNameByHandleW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
        self.kernel.GetFinalPathNameByHandleW.restype = ctypes.c_uint32
        self.kernel.ReadFile.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
                                        ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
        self.kernel.ReadFile.restype = ctypes.c_int
        self.kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        self.kernel.CloseHandle.restype = ctypes.c_int

    @contextmanager
    def _open(self, name, *, parent=None, directory):
        c = self.ctypes
        buffer = c.create_unicode_buffer(name)
        size = len(name.encode("utf-16-le"))
        if size > 65_532:
            raise ValueError("Windows dataset path exceeds native Unicode bound")
        string = self.UnicodeString(size, size + 2, c.cast(buffer, c.c_void_p))
        attributes = self.ObjectAttributes(c.sizeof(self.ObjectAttributes), parent, c.pointer(string), 0x40, None, None)
        handle, status_block = c.c_void_p(), self.IoStatusBlock()
        # SYNCHRONIZE | FILE_READ_ATTRIBUTES | FILE_TRAVERSE (directory) or
        # FILE_READ_DATA (file). No write/delete access or sharing is requested.
        access = 0x00100080 | (0x20 if directory else 0x01)
        # FILE_OPEN_REPARSE_POINT | FILE_SYNCHRONOUS_IO_NONALERT. We do not
        # combine FILE_DIRECTORY_FILE with flags excluded by its documented
        # compatibility list: the handle's attributes establish directory type.
        options = 0x00200020 | (0 if directory else 0x40)
        status = self.nt.NtCreateFile(c.byref(handle), access, c.byref(attributes), c.byref(status_block),
                                     None, 0, 1, 1, options, None, 0)
        if status < 0:
            code = self.nt.RtlNtStatusToDosError(status)
            raise OSError(code, "Windows dataset handle admission failed")
        if not handle.value:
            raise OSError("Windows dataset admission returned no handle")
        try:
            info = self.FileAttributeTagInfo()
            if not self.kernel.GetFileInformationByHandleEx(handle, 9, c.byref(info), c.sizeof(info)):
                raise c.WinError(c.get_last_error())
            if info.FileAttributes & 0x400:
                raise ValueError("Windows dataset reparse points are forbidden")
            if bool(info.FileAttributes & 0x10) != directory or self.kernel.GetFileType(handle) != 1:
                raise ValueError("Windows dataset handle has the wrong file type")
            yield handle.value
        finally:
            if not self.kernel.CloseHandle(handle):
                raise c.WinError(c.get_last_error())

    @staticmethod
    def _path_key(path):
        if path.startswith("\\\\?\\UNC\\"):
            path = "\\\\" + path[8:]
        elif path.startswith("\\\\?\\"):
            path = path[4:]
        return ntpath.normcase(ntpath.normpath(path))

    @contextmanager
    def open_root(self, root):
        path = str(root)
        if path.startswith("\\\\?\\"):
            path = "\\??\\" + path[4:]
        elif path.startswith("\\\\"):
            path = "\\??\\UNC\\" + path[2:]
        else:
            path = "\\??\\" + path
        with self._open(path, directory=True) as handle:
            c = self.ctypes
            length = self.kernel.GetFinalPathNameByHandleW(handle, None, 0, 0)
            if not length:
                raise c.WinError(c.get_last_error())
            if length > 32_768:
                raise ValueError("Windows dataset root path exceeds bound")
            buffer = c.create_unicode_buffer(length + 1)
            written = self.kernel.GetFinalPathNameByHandleW(handle, buffer, length + 1, 0)
            if not written or written > length:
                raise ValueError("Windows dataset root final path could not be verified")
            if self._path_key(buffer.value) != self._path_key(str(root)):
                raise ValueError("Windows dataset root resolved through a changed ancestor")
            yield handle

    def open_relative(self, parent, component, *, directory):
        if not component or component in {".", ".."} or any(value in component for value in ("/", "\\", ":", "\0")):
            raise ValueError("Windows handle-relative name must be a single component")
        return self._open(component, parent=parent, directory=directory)

    def identity(self, handle):
        c = self.ctypes
        info = self.FileIdInfo()
        if not self.kernel.GetFileInformationByHandleEx(handle, 18, c.byref(info), c.sizeof(info)):
            raise c.WinError(c.get_last_error())
        return info.VolumeSerialNumber, bytes(info.FileId)

    def read(self, handle, max_bytes):
        c = self.ctypes
        buffer, received = c.create_string_buffer(max_bytes), c.c_uint32()
        if not self.kernel.ReadFile(handle, buffer, max_bytes, c.byref(received), None):
            raise c.WinError(c.get_last_error())
        return buffer.raw[:received.value]


@dataclass(frozen=True)
class RegisteredDataset:
    dataset_json: str
    provenance_json: str | None


class RegisteredDatasetReader:
    def __init__(self, data_root, *, max_bytes=MAX_DATASET_BYTES, max_provenance_bytes=MAX_PROVENANCE_BYTES):
        self.max_bytes = _limit(max_bytes, MAX_DATASET_BYTES)
        self.max_provenance_bytes = _limit(max_provenance_bytes, MAX_PROVENANCE_BYTES)
        self.data_root = Path(data_root).resolve()
        if not self.data_root.is_dir():
            raise ValueError("data_root must be an explicitly supplied existing directory")
        root_stat = self.data_root.stat()
        self._data_root_identity = (root_stat.st_dev, root_stat.st_ino)
        self._windows_handles = None
        self._windows_root_identity = None
        if os.name == "nt":
            try:
                self._windows_handles = _WindowsDatasetHandles()
                with self._windows_handles.open_root(self.data_root) as root_handle:
                    self._windows_root_identity = self._windows_handles.identity(root_handle)
            except (AttributeError, OSError) as ex:
                reason = (type(ex).__name__ + ": " + str(ex))[:240]
                raise ValueError("race-safe Windows dataset enrollment unavailable: " + reason) from ex

    def read(self, registration: Mapping[str, Any]) -> RegisteredDataset:
        registration = normalize_registration(registration)
        dataset = self.read_bytes(registration["relative_path"], expected_sha256=registration["sha256"],
                                  max_bytes=self.max_bytes).decode("utf-8")
        provenance = None
        if "schema_version" in registration:
            reference = registration["provenance"]
            provenance = self.read_bytes(reference["relative_path"], expected_sha256=reference["sha256"],
                                         max_bytes=self.max_provenance_bytes).decode("utf-8")
        return RegisteredDataset(dataset, provenance)

    def read_bytes(self, relative_path: str, *, expected_sha256: str, max_bytes: int) -> bytes:
        expected_sha256 = sha256(expected_sha256)
        raw = self._read_bounded(relative_path, max_bytes)
        if hashlib.sha256(raw).hexdigest() != expected_sha256:
            raise ValueError("dataset bytes do not match operator registration")
        return raw

    def _read_bounded(self, relative_path: str, max_bytes: int) -> bytes:
        path = _relative_path(relative_path)
        max_bytes = _limit(max_bytes, MAX_ARTIFACT_BYTES)
        target = self.data_root
        for part in path.split("/"):
            target = target / part
            if target.is_symlink():
                raise ValueError("symlink dataset paths are forbidden")
        resolved = target.resolve(strict=True)
        if not resolved.is_relative_to(self.data_root) or not resolved.is_file():
            raise ValueError("dataset path must remain contained in data_root")
        if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"):
            # Resolve each component from a pinned directory descriptor. A
            # symlink swapped after the preliminary checks cannot escape it.
            directory = os.open(self.data_root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            descriptor = None
            try:
                root_stat = os.fstat(directory)
                if (root_stat.st_dev, root_stat.st_ino) != self._data_root_identity:
                    raise ValueError("data_root changed after operator enrollment")
                parts = path.split("/")
                for part in parts[:-1]:
                    child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                    os.close(directory)
                    directory = child
                descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                    raise ValueError("dataset must be a regular file")
                with os.fdopen(descriptor, "rb") as stream:
                    descriptor = None
                    raw = stream.read(max_bytes + 1)
            finally:
                if descriptor is not None:
                    os.close(descriptor)
                os.close(directory)
        elif self._windows_handles is not None:
            # Every component is opened relative to an already verified native
            # directory handle, not by re-resolving a mutable absolute pathname.
            access = self._windows_handles
            with ExitStack() as stack:
                parent = stack.enter_context(access.open_root(self.data_root))
                if access.identity(parent) != self._windows_root_identity:
                    raise ValueError("Windows data_root changed after operator enrollment")
                parts = path.split("/")
                for part in parts[:-1]:
                    parent = stack.enter_context(access.open_relative(parent, part, directory=True))
                file_handle = stack.enter_context(access.open_relative(parent, parts[-1], directory=False))
                raw = access.read(file_handle, max_bytes + 1)
        else:
            raise ValueError("race-safe dataset containment is unavailable on this platform")
        if len(raw) > max_bytes:
            raise ValueError("dataset file exceeds byte bound")
        return raw
