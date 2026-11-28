"""Compare a fresh capture of the metric scripts with the committed golden manifest.

    python -m tests.golden.compare            # capture into a temp folder, compare, report

`compare(manifest, files)` returns one line per difference (a file that is missing, extra or
whose content changed); an empty list means the scripts still write the same bytes. Content is
compared by sha256 of the raw bytes on the platform that made the manifest (Windows, CRLF) and by
the sha256 of the LF-normalised bytes anywhere else, since the scripts write text through Python's
text mode (`capture.digest`).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

from tests.golden import capture

MANIFEST = Path(__file__).with_name("manifest.json")


def load_manifest(path: Path = MANIFEST) -> Dict[str, Dict[str, Any]]:
    """The committed ``{name: {sha256, sha256_lf, bytes}}`` of the golden capture."""
    return json.loads(path.read_text(encoding="utf-8"))


def compare(manifest: Dict[str, Dict[str, Any]], files: Dict[str, Path]) -> List[str]:
    """The differences between ``files`` (a fresh capture) and ``manifest``, one line each:
    missing from the capture, not in the manifest, or different content."""
    fresh = capture.digest(files)
    problems = [f"missing from the capture: {name}" for name in manifest if name not in fresh]
    problems += [f"not in the manifest: {name}" for name in fresh if name not in manifest]
    # Raw bytes where the manifest was made (CRLF on Windows); line-ending-blind elsewhere.
    key = "sha256" if os.name == "nt" else "sha256_lf"
    for name, want in manifest.items():
        got = fresh.get(name)
        if got and got[key] != want[key]:
            problems.append(f"content differs: {name}")
    return problems


def main() -> int:
    """Capture into a temp folder, compare with the manifest, print the differences."""
    out = Path(tempfile.mkdtemp(prefix="golden_")) / "capture"
    try:
        problems = compare(load_manifest(), capture.capture(out))
    finally:
        shutil.rmtree(out.parent, ignore_errors=True)
    print("\n".join(problems) if problems else "identical to the golden manifest")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
