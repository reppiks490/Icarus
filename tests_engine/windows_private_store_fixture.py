"""Private-store fixtures for the ephemeral Windows GitHub runner only.

An elevated runner can default to a group owner for newly created files.
Exercise the real per-user ACLs and DPAPI with the current user as creator.
Do not take ownership of existing files or accept a group as the key owner.
"""
import ctypes
from contextlib import contextmanager
from ctypes import wintypes
import os


@contextmanager
def hosted_store_owner():
    """Temporarily select this test process's own user as new-object owner."""
    if not (os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"):
        yield False
        return

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    api = ctypes.WinDLL("advapi32", use_last_error=True)
    handle = wintypes.HANDLE
    dword = wintypes.DWORD
    ptr = ctypes.c_void_p
    kernel.GetCurrentProcess.restype = handle
    kernel.CloseHandle.argtypes = [handle]
    api.OpenProcessToken.argtypes = [handle, dword, ctypes.POINTER(handle)]
    api.GetTokenInformation.argtypes = [handle, ctypes.c_int, ptr, dword, ctypes.POINTER(dword)]
    api.SetTokenInformation.argtypes = [handle, ctypes.c_int, ptr, dword]
    api.EqualSid.argtypes = [ptr, ptr]

    token_user, token_owner = 1, 4
    query, adjust_default = 0x0008, 0x0080
    token = handle()
    if not api.OpenProcessToken(kernel.GetCurrentProcess(), query | adjust_default, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())

    def information(kind):
        size = dword()
        # TOKEN_USER and TOKEN_OWNER both start with a SID pointer.
        api.GetTokenInformation(token, kind, None, 0, ctypes.byref(size))
        if ctypes.get_last_error() != 122 or size.value < ctypes.sizeof(ptr):
            raise ctypes.WinError(ctypes.get_last_error())
        block = ctypes.create_string_buffer(size.value)
        if not api.GetTokenInformation(token, kind, block, len(block), ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        return block

    def sid(block):
        return ptr.from_buffer(block).value

    def set_owner(block):
        # TOKEN_OWNER contains exactly one pointer. Keep its source buffer
        # alive until the call and the subsequent readback have completed.
        owner = ptr(sid(block))
        if not api.SetTokenInformation(token, token_owner, ctypes.byref(owner), ctypes.sizeof(owner)):
            raise ctypes.WinError(ctypes.get_last_error())
        observed = information(token_owner)
        if not api.EqualSid(sid(observed), sid(block)):
            raise RuntimeError("CI test process default owner readback failed")

    try:
        user = information(token_user)
        prior = information(token_owner)
        changed = not api.EqualSid(sid(user), sid(prior))
        try:
            if changed:
                set_owner(user)
            yield True
        finally:
            if changed:
                set_owner(prior)
    finally:
        kernel.CloseHandle(token)
