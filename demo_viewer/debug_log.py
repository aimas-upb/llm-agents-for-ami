"""
The demo viewer's debug log: everything the agents log, to a file.

The web panel shows only results (`panel_log.py`); this file keeps the rest,
at DEBUG, for every run of the agents: one file per start, for example
`logs/demo_viewer/beia-20261210-142501.log`.

The agents' loggers are built by LoggerFactory with `propagate=False`, so a
handler on the root logger alone would miss them. The handler is therefore
attached to the root logger AND to every logger that exists once the agents
are constructed, and taken off all of them on stop.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional

DEFAULT_LOG_DIR = Path(__file__).resolve().parent.parent / "logs" / "demo_viewer"
LOG_FORMAT = "%(asctime)s [%(name)s] %(levelname)s: %(message)s"


class DebugLog:
    """One debug log file, attached to the agents' loggers while they run."""

    def __init__(self, log_dir: Path = DEFAULT_LOG_DIR) -> None:
        self.log_dir = log_dir
        self.path: Optional[Path] = None
        self._handler: Optional[logging.Handler] = None
        self._attached: List[logging.Logger] = []

    def open(self, profile_id: str) -> Path:
        """Create this run's file and attach it to the root logger.

        Returns the file's path. Call `attach_all` once the agents exist, to
        reach their non-propagating loggers too.
        """
        # 1. A new file per run, named after the profile and the start time.
        self.log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.path = self.log_dir / f"{profile_id}-{stamp}.log"
        self._handler = logging.FileHandler(self.path, encoding="utf-8")
        self._handler.setLevel(logging.DEBUG)
        self._handler.setFormatter(logging.Formatter(LOG_FORMAT))

        # 2. The root logger catches every propagating logger (SPADE, httpx,
        #    ...), down to INFO: their DEBUG is XMPP wire noise.
        root = logging.getLogger()
        _lower_keeping_handlers(root, logging.INFO)
        self._attach(root)
        return self.path

    def attach_all(self) -> None:
        """Attach the file to every logger that exists now and lower each to
        DEBUG, so non-propagating agent loggers are written too."""
        if self._handler is None:
            return
        for name in list(logging.root.manager.loggerDict):
            logger = logging.getLogger(name)
            if not logger.propagate:
                _lower_keeping_handlers(logger, logging.DEBUG)
                self._attach(logger)

    def write(self, message: str) -> None:
        """A line from the viewer itself (for example 'agents started')."""
        logging.getLogger("demo_viewer").info(message)

    def close(self) -> None:
        """Detach the handler everywhere and close the file."""
        for logger in self._attached:
            logger.removeHandler(self._handler)
        self._attached.clear()
        if self._handler is not None:
            self._handler.close()
            self._handler = None

    def _attach(self, logger: logging.Logger) -> None:
        """Add the handler to `logger` once."""
        if self._handler not in logger.handlers:
            logger.addHandler(self._handler)
            self._attached.append(logger)


def _lower_keeping_handlers(logger: logging.Logger, level: int) -> None:
    """Lower `logger` to `level` without making its own handlers chattier.

    The agents' console and file handlers have no level of their own, so they
    print whatever their logger lets through. Each is pinned to the logger's
    current level first; only the debug file then receives the extra records.
    """
    current = logger.getEffectiveLevel()
    if current <= level:
        return
    for handler in logger.handlers:
        if handler.level == logging.NOTSET:
            handler.setLevel(current)
    logger.setLevel(level)
