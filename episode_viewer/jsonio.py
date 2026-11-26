"""Tolerant JSON reading and small helpers shared by the viewer's modules.

The result folders hold files the viewer cannot trust: a zero-byte episode file exists (the
record-shape scan found one), and a record can carry ``null`` where a dict is expected. So
reading never raises; it returns the error next to the data and the caller decides how to
show it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional, Tuple


def read_json(path: Path) -> Tuple[Any, Optional[str]]:
    """``(data, None)`` for a readable JSON file, ``(None, "<reason>")`` otherwise.

    The reason names the file and the failure (missing, zero bytes, invalid JSON), so it can
    go straight into a response's ``load_errors``.
    """
    # 1. A missing file and an unreadable one are both "no data", with different reasons.
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, f"{path.name}: file not found"
    except OSError as exc:
        return None, f"{path.name}: cannot be read ({exc.__class__.__name__})"
    # 2. A zero-byte file is the one malformed file known to exist in the real results.
    if not raw.strip():
        return None, f"{path.name}: file is empty (0 bytes)"
    # 3. Anything else that does not parse is reported with the parser's own position.
    try:
        return json.loads(raw), None
    except json.JSONDecodeError as exc:
        return None, f"{path.name}: invalid JSON ({exc.msg} at char {exc.pos})"


def dig(obj: Any, *keys: str, default: Any = None) -> Any:
    """``obj[k1][k2]...`` where any step that is not a dict (or lacks the key) gives
    ``default``. Used for the optional corners of ``run.json`` and the records."""
    for key in keys:
        if not isinstance(obj, dict) or key not in obj:
            return default
        obj = obj[key]
    return obj


def as_dict(value: Any) -> dict:
    """``value`` when it is a dict, else an empty dict (a null ``structure`` is common)."""
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list:
    """``value`` when it is a list, else an empty list."""
    return value if isinstance(value, list) else []
