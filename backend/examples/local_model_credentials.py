"""Current-user Windows DPAPI storage for local model configuration."""

import base64
import ctypes
import json
import os
from pathlib import Path
from ctypes import wintypes


def config_path():
    return Path(os.environ["LOCALAPPDATA"]) / "BaoyanAgent" / "xhs-model-config.dpapi"


def transform(data, *, decrypt=False):
    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD),
                    ("data", ctypes.POINTER(ctypes.c_ubyte))]

    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    destination = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                         ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if not function(ctypes.byref(source), None, None, None, None, 1,
                    ctypes.byref(destination)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(destination.data, destination.size)
    finally:
        kernel.LocalFree(destination.data)


def save_config(config, path=None):
    path = path or config_path()
    encrypted = transform(json.dumps(config).encode("utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(base64.b64encode(encrypted))
    temporary.replace(path)


def load_config(path=None):
    path = path or config_path()
    if not path.exists():
        return None
    result = json.loads(transform(base64.b64decode(path.read_bytes()), decrypt=True))
    if not isinstance(result, dict) or not all(
        isinstance(result.get(key), str) and result[key]
        for key in ("provider", "base_url", "model", "api_key")
    ):
        raise ValueError("Saved model configuration is incomplete")
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clear", action="store_true", required=True)
    parser.parse_args()
    config_path().unlink(missing_ok=True)
    print("Saved model configuration cleared")
