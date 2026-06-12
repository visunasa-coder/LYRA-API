from __future__ import annotations

import ctypes
import os
import threading
from pathlib import Path

from ctypes import wintypes


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("data", ctypes.POINTER(ctypes.c_byte)),
    ]


def _protect(data: bytes, description: str) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI is required for local provider secrets.")

    source_buffer = ctypes.create_string_buffer(data)
    source = _DataBlob(
        len(data),
        ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_byte)),
    )
    destination = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    if not crypt32.CryptProtectData(
        ctypes.byref(source),
        description,
        None,
        None,
        None,
        0x01,
        ctypes.byref(destination),
    ):
        raise ctypes.WinError()

    try:
        return ctypes.string_at(destination.data, destination.size)
    finally:
        kernel32.LocalFree(ctypes.cast(destination.data, ctypes.c_void_p))


def _unprotect(data: bytes) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI is required for local provider secrets.")

    source_buffer = ctypes.create_string_buffer(data)
    source = _DataBlob(
        len(data),
        ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_byte)),
    )
    destination = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DataBlob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    if not crypt32.CryptUnprotectData(
        ctypes.byref(source),
        None,
        None,
        None,
        None,
        0x01,
        ctypes.byref(destination),
    ):
        raise ctypes.WinError()

    try:
        return ctypes.string_at(destination.data, destination.size)
    finally:
        kernel32.LocalFree(ctypes.cast(destination.data, ctypes.c_void_p))


class SecretStore:
    def __init__(
        self,
        path: Path,
        description: str = "LYRA provider credential",
        environment_variable: str | None = None,
    ):
        self.path = path
        self.description = description
        self.environment_variable = environment_variable
        self._lock = threading.Lock()
        self._cached_mtime_ns: int | None = None
        self._cached_value: str | None = None

    def configured(self) -> bool:
        try:
            return bool(self.get())
        except (OSError, RuntimeError, UnicodeError):
            return False

    def get(self) -> str | None:
        try:
            modified_at = self.path.stat().st_mtime_ns
            encrypted = self.path.read_bytes()
        except FileNotFoundError:
            with self._lock:
                self._cached_mtime_ns = None
                self._cached_value = None
            if self.environment_variable:
                value = os.getenv(self.environment_variable, "").strip()
                return value or None
            return None
        with self._lock:
            if (
                self._cached_mtime_ns == modified_at
                and self._cached_value is not None
            ):
                return self._cached_value
        if not encrypted:
            with self._lock:
                self._cached_mtime_ns = modified_at
                self._cached_value = None
            return None
        value = _unprotect(encrypted).decode("utf-8")
        with self._lock:
            self._cached_mtime_ns = modified_at
            self._cached_value = value
        return value

    def set(self, value: str) -> None:
        clean_value = value.strip()
        if not clean_value:
            raise ValueError("Secret cannot be empty.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        encrypted = _protect(clean_value.encode("utf-8"), self.description)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_bytes(encrypted)
        try:
            os.chmod(temporary, 0o600)
        except (NotImplementedError, OSError):
            # DPAPI already protects the payload; on Windows the chmod call is
            # only a best-effort file permission tightening step.
            pass
        temporary.replace(self.path)
        with self._lock:
            self._cached_mtime_ns = self.path.stat().st_mtime_ns
            self._cached_value = clean_value
