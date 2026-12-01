"""
jarvis/core/credential_manager.py
Secure Credential Manager for JARVIS.
Uses native Windows Credential Manager (Win32 advapi32 CredWriteW / CredReadW / CredDeleteW)
as the primary secure store, with environment variable fallback for local development.
Never stores keys in SQLite, frontend code, or logs.
"""

import os
import sys
import ctypes
from ctypes import wintypes
from typing import Optional

SERVICE_PREFIX = "JARVIS_AI"
KEY_XAI_API = "XAI_API_KEY"
KEY_VOICE_API = "VOICE_PROVIDER_API_KEY"

# Win32 Credential Manager constants
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2


if sys.platform == "win32":
    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    _CredReadW = _advapi32.CredReadW
    _CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_CREDENTIALW))]
    _CredReadW.restype = wintypes.BOOL

    _CredWriteW = _advapi32.CredWriteW
    _CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIALW), wintypes.DWORD]
    _CredWriteW.restype = wintypes.BOOL

    _CredDeleteW = _advapi32.CredDeleteW
    _CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _CredDeleteW.restype = wintypes.BOOL

    _CredFree = _advapi32.CredFree
    _CredFree.argtypes = [ctypes.c_void_p]
    _CredFree.restype = None


class CredentialManager:
    """Manages API credentials securely using Windows Credential Manager."""

    @staticmethod
    def _target_name(key_name: str) -> str:
        return f"{SERVICE_PREFIX}:{key_name}"

    @staticmethod
    def _is_placeholder(value: Optional[str]) -> bool:
        if not value:
            return True
        cleaned = value.strip()
        if not cleaned:
            return True
        lower = cleaned.lower()
        return lower in {
            "your_xai_api_key_here",
            "your_openai_api_key_here",
            "your_api_key_here",
            "changeme",
            "none",
        }

    @classmethod
    def get_secret(cls, key_name: str) -> Optional[str]:
        """
        Retrieves a secret from Windows Credential Manager first,
        then falls back to process environment variables (.env in dev).
        """
        # 1. Windows Credential Manager
        if sys.platform == "win32":
            target = cls._target_name(key_name)
            cred_ptr = ctypes.POINTER(_CREDENTIALW)()
            if _CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(cred_ptr)):
                try:
                    cred = cred_ptr.contents
                    if cred.CredentialBlobSize > 0 and cred.CredentialBlob:
                        raw = bytes(cred.CredentialBlob[:cred.CredentialBlobSize])
                        val = raw.decode("utf-16-le", errors="ignore").strip("\x00").strip()
                        if not cls._is_placeholder(val):
                            return val
                finally:
                    _CredFree(cred_ptr)

        # 2. Development environment variable fallback
        env_val = os.getenv(key_name, "").strip()
        if not cls._is_placeholder(env_val):
            return env_val

        return None

    @classmethod
    def set_secret(cls, key_name: str, secret_value: str) -> bool:
        """Stores a secret securely in Windows Credential Manager."""
        if not secret_value or cls._is_placeholder(secret_value):
            return False
        cleaned = secret_value.strip()

        if sys.platform == "win32":
            blob_bytes = cleaned.encode("utf-16-le")
            blob_array = (ctypes.c_ubyte * len(blob_bytes)).from_buffer_copy(blob_bytes)
            cred = _CREDENTIALW()
            cred.Flags = 0
            cred.Type = CRED_TYPE_GENERIC
            cred.TargetName = cls._target_name(key_name)
            cred.Comment = "JARVIS AI Desktop Assistant Credential"
            cred.CredentialBlobSize = len(blob_bytes)
            cred.CredentialBlob = blob_array
            cred.Persist = CRED_PERSIST_LOCAL_MACHINE
            cred.AttributeCount = 0
            cred.Attributes = None
            cred.TargetAlias = None
            cred.UserName = os.getenv("USERNAME", "JARVIS")

            ok = bool(_CredWriteW(ctypes.byref(cred), 0))
            if ok:
                # Keep current process env in sync for libraries reading env vars if needed,
                # without writing to .env or disk.
                os.environ[key_name] = cleaned
            return ok

        os.environ[key_name] = cleaned
        return True

    @classmethod
    def delete_secret(cls, key_name: str) -> bool:
        """Removes a secret from Windows Credential Manager and current env."""
        os.environ.pop(key_name, None)
        if sys.platform == "win32":
            return bool(_CredDeleteW(cls._target_name(key_name), CRED_TYPE_GENERIC, 0))
        return True

    @classmethod
    def has_secret(cls, key_name: str) -> bool:
        """Returns True if a non-placeholder secret exists."""
        return cls.get_secret(key_name) is not None

    @classmethod
    def get_xai_api_key(cls) -> Optional[str]:
        """Returns the configured XAI_API_KEY from secure storage or dev env."""
        return cls.get_secret(KEY_XAI_API)

    @classmethod
    def get_masked_preview(cls, key_name: str) -> str:
        """Returns a safe masked preview (e.g. 'xai-****...abcd') without exposing the secret."""
        val = cls.get_secret(key_name)
        if not val:
            return "Not Configured"
        if len(val) <= 8:
            return "****"
        return f"{val[:4]}...{val[-4:]}"
