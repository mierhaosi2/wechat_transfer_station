# encoding:utf-8
"""WeWork JSON cache helpers."""

import json
import os
import tempfile
import threading
import time
from typing import Any

_PATH_LOCKS = {}
_PATH_LOCKS_GUARD = threading.Lock()
_REPLACE_RETRY_ATTEMPTS = 100
_REPLACE_RETRY_DELAY_SECONDS = 0.01


def _get_path_lock(path: str) -> threading.Lock:
    key = os.path.abspath(path)
    with _PATH_LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _PATH_LOCKS[key] = lock
        return lock


def read_json(path: str):
    """Read a JSON file while coordinating with in-process cache writers."""
    path = os.path.abspath(path)
    with _get_path_lock(path):
        for attempt in range(_REPLACE_RETRY_ATTEMPTS):
            try:
                with open(path, "r", encoding="utf-8") as file:
                    return json.load(file)
            except FileNotFoundError:
                return None
            except PermissionError:
                if attempt + 1 == _REPLACE_RETRY_ATTEMPTS:
                    raise
                time.sleep(_REPLACE_RETRY_DELAY_SECONDS)


def _replace_with_retry(src_path: str, dst_path: str) -> None:
    # Windows refuses to replace a file while another handle is reading it.
    for attempt in range(_REPLACE_RETRY_ATTEMPTS):
        try:
            os.replace(src_path, dst_path)
            return
        except PermissionError:
            if attempt + 1 == _REPLACE_RETRY_ATTEMPTS:
                raise
            time.sleep(_REPLACE_RETRY_DELAY_SECONDS)


def write_json_atomic(path: str, data: Any, *, indent: int = 4) -> None:
    """Atomically replace a JSON cache file with new contents."""
    path = os.path.abspath(path)
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)

    with _get_path_lock(path):
        fd, tmp_path = tempfile.mkstemp(
            prefix=f".{os.path.basename(path)}.",
            suffix=".tmp",
            dir=directory,
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                fd = -1
                json.dump(data, file, ensure_ascii=False, indent=indent)
                file.flush()
                os.fsync(file.fileno())
            _replace_with_retry(tmp_path, path)
        finally:
            if fd >= 0:
                os.close(fd)
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
