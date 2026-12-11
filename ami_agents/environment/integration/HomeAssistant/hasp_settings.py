"""
HASP's settings: which Home Assistant, which areas, which clock, which port.

A HASP profile is a home's config file (beside hasp.py, for example
`beia.yaml` for the BEIA lab): its `semantic:` block types the home's
devices, and its `hasp:` block says how HASP serves it.

    hasp:
      areas: [peroni_22, garaj, telemetrie, invertoare, solaredge]
      clock_entity: sensor.sim_time
      port: 8080

Every setting is resolved the same way, first match wins:

    1. the profile's `hasp:` block
    2. the environment variable set in the shell
    3. the same variable in the repository's .env (read here, for example for
       HA_TOKEN; os.environ is not changed). HASP_DOTENV names another file;
       empty, no file is read (the tests use that)
    4. the built-in default

so environment variables only ever supply defaults: a profile can override
any of them. A profile also serves as the home's SEMANTIC_CONFIG unless its
`hasp:` block names another file.

The profile is chosen by the HASP_PROFILE environment variable
(`HASP_PROFILE=beia uvicorn hasp:app`), or passed to `load` directly. `<name>` is a file beside hasp.py
without `.yaml` (`beia`), or a path. With no profile, HASP runs on the
environment variables alone, as it always has.

| `hasp:` key       | environment variable | default                               |
|-------------------|----------------------|---------------------------------------|
| `ha_url`          | HA_URL               | ws://localhost:8123/api/websocket     |
| `ha_base_url`     | HA_BASE_URL          | `ha_url` as http(s), without the path |
| `ha_token`        | HA_TOKEN             | (required; keep it in .env)           |
| `areas`           | AREAS                | all areas                             |
| `base_ws_uri`     | BASE_WS_URI          | http://localhost:<port>/              |
| `clock_entity`    | CLOCK_ENTITY         | none: no /_clock                      |
| `semantic_config` | SEMANTIC_CONFIG      | the profile file itself               |
| `host`            | HASP_HOST            | 0.0.0.0                               |
| `port`            | PORT                 | 8080                                  |
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Set

import yaml
from dotenv import dotenv_values

HERE = Path(__file__).resolve().parent
# HomeAssistant/ -> integration/ -> environment/ -> ami_agents/ -> repository
DOTENV_PATH = HERE.parents[3] / ".env"

DEFAULT_HA_URL = "ws://localhost:8123/api/websocket"
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8080

# `hasp:` key -> the environment variable that supplies its default.
ENV_VARS = {
    "ha_url": "HA_URL",
    "ha_base_url": "HA_BASE_URL",
    "ha_token": "HA_TOKEN",
    "areas": "AREAS",
    "base_ws_uri": "BASE_WS_URI",
    "clock_entity": "CLOCK_ENTITY",
    "semantic_config": "SEMANTIC_CONFIG",
    "host": "HASP_HOST",
    "port": "PORT",
}

class ProfileError(ValueError):
    """A profile that cannot be found or read; the message says which."""


@dataclass
class HaspSettings:
    """Everything HASP needs to serve one home."""

    ha_url: str
    ha_base_url: str
    ha_token: str
    areas: Set[str] = field(default_factory=set)       # empty: every area
    base_ws_uri: str = f"http://localhost:{DEFAULT_PORT}/"
    clock_entity: str = ""
    semantic_config: Optional[str] = None
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    profile_path: Optional[Path] = None

    def describe(self) -> str:
        """One line for HASP's start-up log."""
        return (f"profile={self.profile_path or '(none)'} "
                f"AREAS={sorted(self.areas) if self.areas else 'ALL'} "
                f"BASE_WS_URI={self.base_ws_uri} "
                f"CLOCK_ENTITY={self.clock_entity or '(none)'} "
                f"SEMANTIC_CONFIG={self.semantic_config or '(none: defaults only)'} "
                f"HA={self.ha_base_url} listen={self.host}:{self.port}")


# -- finding a profile ------------------------------------------------------------


def profile_path(name: str) -> Path:
    """The file of profile `name`: a path as given, else `<name>.yaml` (or
    `<name>`) beside hasp.py. Raises ProfileError when there is none."""
    for candidate in (Path(name), HERE / f"{name}.yaml", HERE / name):
        if candidate.is_file():
            return candidate.resolve()
    known = sorted(p.stem for p in HERE.glob("*.yaml") if _has_hasp_block(p))
    raise ProfileError(f"No HASP profile {name!r}; profiles beside hasp.py: "
                       f"{', '.join(known) or 'none'}")


def _has_hasp_block(path: Path) -> bool:
    """True for a YAML file with a `hasp:` block (for the error message)."""
    try:
        return isinstance((yaml.safe_load(path.read_text()) or {}).get("hasp"), dict)
    except Exception:  # noqa: BLE001 - not a profile
        return False


# -- resolving the settings ---------------------------------------------------------


def load(env: Optional[Mapping[str, str]] = None,
         profile: Optional[str] = None) -> HaspSettings:
    """The settings for the selected profile (see the module docstring).

    `profile` is the profile's name or path; None falls back to
    HASP_PROFILE, and then to no profile. `env` defaults to the
    shell's environment over the repository's .env. Raises ProfileError for a
    missing or malformed profile.
    """
    env = default_env() if env is None else env

    # 1. The profile's `hasp:` block, if a profile is chosen.
    name = profile or env.get("HASP_PROFILE") or None
    path = profile_path(name) if name else None
    block: Dict[str, Any] = {}
    if path is not None:
        data = yaml.safe_load(path.read_text()) or {}
        block = data.get("hasp") or {}
        if not isinstance(block, dict):
            raise ProfileError(f"{path}: `hasp:` must be a mapping")
        unknown = set(block) - set(ENV_VARS)
        if unknown:
            raise ProfileError(f"{path}: unknown `hasp:` keys {sorted(unknown)}; "
                               f"known: {sorted(ENV_VARS)}")

    def pick(key: str) -> Optional[str]:
        """The profile's value, else the environment's, else None."""
        if key in block and block[key] is not None:
            return block[key]
        value = env.get(ENV_VARS[key])
        return value if value not in (None, "") else None

    # 2. Each setting, defaults derived where one setting follows another.
    ha_url = str(pick("ha_url") or DEFAULT_HA_URL)
    port = int(pick("port") or DEFAULT_PORT)
    # A profile is its own home config: the environment's SEMANTIC_CONFIG
    # (for example .env's) applies only when no profile is chosen.
    if path is not None:
        semantic = block.get("semantic_config") or str(path)
    else:
        semantic = pick("semantic_config")
    return HaspSettings(
        ha_url=ha_url,
        ha_base_url=str(pick("ha_base_url") or _http_base(ha_url)).rstrip("/"),
        ha_token=str(pick("ha_token") or "").strip(),
        areas=_areas(pick("areas")),
        base_ws_uri=str(pick("base_ws_uri") or f"http://localhost:{port}/"),
        clock_entity=str(pick("clock_entity") or "").strip(),
        semantic_config=str(semantic) if semantic else None,
        host=str(pick("host") or DEFAULT_HOST),
        port=port,
        profile_path=path,
    )


def default_env() -> Dict[str, str]:
    """The environment defaults: the .env file (the repository's, or
    HASP_DOTENV's; none when HASP_DOTENV is empty), overridden by the shell's
    variables."""
    values: Dict[str, str] = {}
    dotenv = os.environ.get("HASP_DOTENV", str(DOTENV_PATH))
    if dotenv and Path(dotenv).is_file():
        values = {k: v for k, v in dotenv_values(dotenv).items() if v is not None}
    return {**values, **os.environ}


def _http_base(ha_url: str) -> str:
    """Home Assistant's HTTP base from its WebSocket URL."""
    return (ha_url.replace("ws://", "http://").replace("wss://", "https://")
            .split("/api/websocket")[0])


def _areas(value: Any) -> Set[str]:
    """Area ids from a list (profile) or a comma-separated string (AREAS)."""
    if value is None:
        return set()
    items = value if isinstance(value, (list, tuple, set)) else str(value).split(",")
    return {str(a).strip() for a in items if str(a).strip()}
