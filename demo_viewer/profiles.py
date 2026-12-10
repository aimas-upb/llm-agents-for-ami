"""
Environment profiles: which smart environment the demo viewer drives.

A profile is one YAML file under `demo_viewer/profiles/`, named after its id
(`beia.yaml` -> profile `beia`). It says which `environment.yaml` entry the
agents load, where the environment's platform root (the HASP / Yggdrasil entry
point of its knowledge graph) is, whether a Home Assistant dashboard is shown,
which environment variables the agents need, and the requests of the
predefined sequence.

Flow, for `--profile beia`:
    load_profile("beia")
      -> reads profiles/beia.yaml, substituting ${VAR:-default} from os.environ
      -> reads each tests/BEIA/cases/*.json `query` into sequence.requests
    AgentStack.start(profile)
      -> apply_env(profile): CURRENT_ENVIRONMENT, CLOCK_SOURCE, ... set for the
         agents; the previous values are kept and put back by restore_env()

Every key below is read by this module; a profile is validated on load, so a
typo fails at start rather than half-way through a demo.
"""

from __future__ import annotations

import glob
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = Path(__file__).resolve().parent / "profiles"

# Defaults, used when a profile leaves a key out.
DEFAULT_LIVE_CONFIRMATION_TIMEOUT_S = 600.0
DEFAULT_SEQUENCE_CONFIRMATION_TIMEOUT_S = 5.0
DEFAULT_SEQUENCE_REQUEST_TIMEOUT_S = 300.0
DEFAULT_DISCOVERY_TIMEOUT_S = 300.0
DEFAULT_HA_DASHBOARD_PATH = "/home/overview"

_VAR = re.compile(r"\$\{([^}]+)\}")


# -- data ---------------------------------------------------------------------


@dataclass
class HomeAssistantView:
    """The Home Assistant dashboard shown in the viewer's left panel."""

    url: str
    dashboard_path: str = DEFAULT_HA_DASHBOARD_PATH


@dataclass
class SequenceConfig:
    """The predefined interaction sequence, and its timing."""

    requests: List[str] = field(default_factory=list)
    confirmation_timeout: float = DEFAULT_SEQUENCE_CONFIRMATION_TIMEOUT_S
    request_timeout: float = DEFAULT_SEQUENCE_REQUEST_TIMEOUT_S


@dataclass
class Profile:
    """One environment the viewer can drive."""

    id: str
    name: str
    environment: str
    platform_root: str
    home_assistant: Optional[HomeAssistantView] = None
    env_vars: Dict[str, str] = field(default_factory=dict)
    live_confirmation_timeout: float = DEFAULT_LIVE_CONFIRMATION_TIMEOUT_S
    discovery_timeout: float = DEFAULT_DISCOVERY_TIMEOUT_S
    sequence: SequenceConfig = field(default_factory=SequenceConfig)
    prerequisites: List[str] = field(default_factory=list)

    def to_public_dict(self) -> Dict[str, Any]:
        """What the browser needs to render the page for this profile."""
        return {
            "id": self.id,
            "name": self.name,
            "environment": self.environment,
            "platform_root": self.platform_root,
            "home_assistant": (
                {"dashboard_path": self.home_assistant.dashboard_path}
                if self.home_assistant else None),
            "sequence": list(self.sequence.requests),
            "prerequisites": list(self.prerequisites),
        }


# -- substitution ---------------------------------------------------------------


def substitute_env(value: Any, env: Optional[Dict[str, str]] = None) -> Any:
    """`value` with every ${VAR} / ${VAR:-default} replaced from `env`.

    The same syntax as ConfigLoader.load_with_env_vars, but over a parsed value
    and an explicit environment, so tests need not touch os.environ. An unset
    ${VAR} without a default is left as written, which makes the gap visible.
    """
    env = os.environ if env is None else env

    # 1. Strings: substitute each ${...}.
    if isinstance(value, str):
        def replace(match: "re.Match[str]") -> str:
            expr = match.group(1)
            if ":-" in expr:
                name, default = expr.split(":-", 1)
                return env.get(name) or default
            return env.get(expr, match.group(0))
        return _VAR.sub(replace, value)

    # 2. Containers: recurse.
    if isinstance(value, dict):
        return {k: substitute_env(v, env) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute_env(v, env) for v in value]
    return value


# -- loading ---------------------------------------------------------------------


def list_profiles(profiles_dir: Path = PROFILES_DIR) -> List[str]:
    """The ids of the profiles found in `profiles_dir`, sorted."""
    return sorted(p.stem for p in profiles_dir.glob("*.yaml"))


def requests_from_cases(pattern: str, root: Path = PROJECT_ROOT) -> List[str]:
    """The `query` of every case file matching `pattern`, in file-name order.

    `pattern` is a glob relative to the repository root, for example
    "tests/BEIA/cases/*.json". Files without a `query` are skipped.
    """
    queries = []
    for path in sorted(glob.glob(str(root / pattern))):
        with open(path, encoding="utf-8") as handle:
            query = (json.load(handle) or {}).get("query")
        if isinstance(query, str) and query.strip():
            queries.append(query.strip())
    return queries


def load_profile(profile_id: str, profiles_dir: Path = PROFILES_DIR,
                 env: Optional[Dict[str, str]] = None,
                 root: Path = PROJECT_ROOT) -> Profile:
    """The profile `profile_id`, read from `<profiles_dir>/<profile_id>.yaml`.

    Raises FileNotFoundError for an unknown id and ValueError for a profile
    missing a required key (`name`, `environment`, `platform_root`) or naming
    no requests source for its sequence.
    """
    # 1. Read and substitute.
    path = profiles_dir / f"{profile_id}.yaml"
    if not path.is_file():
        raise FileNotFoundError(
            f"No profile '{profile_id}' (expected {path}); "
            f"available: {', '.join(list_profiles(profiles_dir)) or 'none'}")
    with open(path, encoding="utf-8") as handle:
        raw = substitute_env(yaml.safe_load(handle) or {}, env)

    # 2. Required keys.
    missing = [k for k in ("name", "environment", "platform_root") if not raw.get(k)]
    if missing:
        raise ValueError(f"Profile {path} lacks {', '.join(missing)}")

    # 3. The optional Home Assistant dashboard.
    ha_raw = raw.get("home_assistant") or None
    home_assistant = None
    if ha_raw:
        if not ha_raw.get("url"):
            raise ValueError(f"Profile {path}: home_assistant needs a url")
        home_assistant = HomeAssistantView(
            url=str(ha_raw["url"]).rstrip("/"),
            dashboard_path=str(ha_raw.get("dashboard_path") or DEFAULT_HA_DASHBOARD_PATH))

    # 4. The sequence: requests listed inline, read from case files, or both
    #    (inline ones first).
    seq_raw = raw.get("sequence") or {}
    requests = [str(r).strip() for r in seq_raw.get("requests") or [] if str(r).strip()]
    if seq_raw.get("requests_from_cases"):
        requests += requests_from_cases(str(seq_raw["requests_from_cases"]), root)
    sequence = SequenceConfig(
        requests=requests,
        confirmation_timeout=float(seq_raw.get(
            "confirmation_timeout", DEFAULT_SEQUENCE_CONFIRMATION_TIMEOUT_S)),
        request_timeout=float(seq_raw.get(
            "request_timeout", DEFAULT_SEQUENCE_REQUEST_TIMEOUT_S)),
    )

    # 5. Everything else.
    live_raw = raw.get("live_chat") or {}
    return Profile(
        id=profile_id,
        name=str(raw["name"]),
        environment=str(raw["environment"]),
        platform_root=str(raw["platform_root"]),
        home_assistant=home_assistant,
        env_vars={str(k): str(v) for k, v in (raw.get("env_vars") or {}).items()},
        live_confirmation_timeout=float(live_raw.get(
            "confirmation_timeout", DEFAULT_LIVE_CONFIRMATION_TIMEOUT_S)),
        discovery_timeout=float(raw.get("discovery_timeout", DEFAULT_DISCOVERY_TIMEOUT_S)),
        sequence=sequence,
        prerequisites=[str(p) for p in raw.get("prerequisites") or []],
    )


# -- the agents' environment ----------------------------------------------------


def apply_env(profile: Profile) -> Dict[str, Optional[str]]:
    """Set the environment variables the agents read for `profile`.

    Sets CURRENT_ENVIRONMENT (which environment.yaml entry is loaded) and the
    profile's `env_vars`. Returns the previous values, to give to
    `restore_env` when the agents stop, so a profile run after this one does
    not inherit, for example, BEIA's simulated clock.
    """
    wanted = {"CURRENT_ENVIRONMENT": profile.environment, **profile.env_vars}
    previous = {name: os.environ.get(name) for name in wanted}
    os.environ.update(wanted)
    return previous


def restore_env(previous: Dict[str, Optional[str]]) -> None:
    """Put back the variables `apply_env` changed (unset the ones it created)."""
    for name, value in previous.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


def same_origin(url: str, root: str) -> bool:
    """True when `url` is on the same scheme/host/port as `root`.

    Guards the KG explorer's fetch: it may only read the environment's own
    graph, never be pointed at an arbitrary host.
    """
    a, b = urlparse(url), urlparse(root)
    return bool(a.scheme in ("http", "https") and a.netloc) and \
        (a.scheme, a.netloc) == (b.scheme, b.netloc)
