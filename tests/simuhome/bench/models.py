"""Per-step model choices: a variant file -> one LLM client per step.

A variant names the model each reasoning step uses. Any OpenAI-compatible
endpoint works: no `base_url` means OpenAI; Ollama serves the same API at
`http://localhost:11434/v1`.

    name: mini-all
    segmentation:  {model: gpt-5-mini, reasoning_effort: low}
    structuring:   {model: gpt-5-mini, reasoning_effort: medium}
    planning:
      explicit:    {model: gpt-5-nano, reasoning_effort: low}
      general:     {model: gpt-5-mini, reasoning_effort: medium}
    profiling:     {model: gpt-5-nano, reasoning_effort: low}
    guarding:      {model: gpt-5-nano, reasoning_effort: low}
    response:      {model: gpt-5-mini, reasoning_effort: low}
    judge:         {model: gpt-4o-mini, temperature: 0.5}

Profiling (a dependency plan's checklist call) and guarding (the condition-guard
call) use the agents' small model, `planning.explicit`, unless named: a variant
written before they had their own entries runs as it did.

Endpoints can be named once, under `providers`, and a step points at one with
`provider:`; "openai" and "local" (Ollama on its default port) are built in. The
steps may sit under a `models:` key, so a harness config (`harness.py`) with its
`run:` and `evaluate:` sections is itself a variant file:

    providers:
      local: {base_url: http://gpu-box:8000/v1}       # overrides the built-in one
    models:
      segmentation: {provider: local, model: "qwen3:8b", temperature: 0}
      structuring:  {provider: openai, model: gpt-5-mini, reasoning_effort: low}

A step's own `base_url` / `api_key_env` win over its provider's.

How a step builds its prompt is a second kind of choice, named under the top-level
`prompt_variants:` (one entry per step; the axes and options are declared by the step,
`ami_agents/shared/utils/prompt_variants.py`). An axis left out is its default:

    prompt_variants:
      structuring: {context: json, constraint: schema}

The run applies it to the agents' config (`run.apply_prompt_variants`), and it is part
of the step cache's key, so a changed prompt never reuses a cached result.

Flow:
    load_variant(path)       YAML -> Variant (every step filled, defaults below; plus
                             its `prompt_variants:`, below)
    ModelSpec.ua_config()    the UA's LLMClientConfig for that step
    ModelSpec.isa_config()   the ISA's LLMClientConfig for that step
    ModelSpec.call_kwargs()  temperature, or reasoning effort + token budget
    close_clients()          close the clients made so far, in the loop that used them

Reasoning models are recognised by name, as the agents do (`o*`, `gpt-5*`):
they get `reasoning_effort` and `max_completion_tokens`, the others
`temperature` and `max_tokens`. A local model whose name starts with "o" would
be misread; give it a tag that does not.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import yaml
from openai import AsyncOpenAI

from ami_agents.agents.interaction_solver.utils.llm_client import (
    LLMClientConfig as ISAClientConfig,
)
from ami_agents.agents.user_assistant.utils.llm_client import (
    LLMClientConfig as UAClientConfig,
    is_reasoning_model,
)
from ami_agents.shared.utils import prompt_variants

OPENAI_URL = "https://api.openai.com/v1"
# One request may take this long before it counts as failed (seconds). The environment
# variable BENCH_REQUEST_TIMEOUT raises it for a run whose one request holds a whole
# thinking step (`decoding: genre`, a Qwen3 model: thinking, free answer and beam search).
REQUEST_TIMEOUT = float(os.getenv("BENCH_REQUEST_TIMEOUT", "180"))

STEPS = ("segmentation", "structuring", "planning.explicit", "planning.general",
         "profiling", "guarding", "response", "judge")

# The endpoints a step can name with `provider:`. OpenAI is the client's own
# default (no base_url), so a spec naming it hashes as one that names nothing.
PROVIDERS: Dict[str, Dict[str, Any]] = {
    "openai": {},
    "local": {"base_url": "http://localhost:11434/v1"},
}
# The steps that, unnamed, run on the variant's planning.explicit model -- as
# the agents do (`agent.explicit_llm`).
INHERIT_EXPLICIT = ("profiling", "guarding")

# The clients `ModelSpec.client` has made and not yet closed. Each episode runs
# in its own event loop (`asyncio.run`), so its clients must be closed in that
# loop: left to the garbage collector, they would be closed during a later
# episode, on the dead loop's connections ("Event loop is closed").
_OPEN_CLIENTS: List[AsyncOpenAI] = []


async def close_clients() -> None:
    """Close every client made since the last call. Called at the end of an
    episode, inside its event loop; a client that fails to close is dropped
    (its connections die with the loop anyway)."""
    # 1. Take the list first, so a client made while closing is kept for next time.
    clients = list(_OPEN_CLIENTS)
    _OPEN_CLIENTS.clear()
    # 2. Close each one; a failure only loses an idle connection.
    for client in clients:
        try:
            await client.close()
        except Exception:  # noqa: BLE001 - best effort at teardown
            pass


@dataclass(frozen=True)
class ModelSpec:
    """One step's model and how it is called."""

    model: str
    base_url: Optional[str] = None
    api_key_env: Optional[str] = None
    temperature: float = 0.0
    reasoning_effort: Optional[str] = None
    max_tokens: Optional[int] = None
    api: str = "auto"

    def __post_init__(self):
        """Reject misspelled API names instead of silently using a different endpoint."""
        if self.api not in ("auto", "chat-completions", "responses"):
            raise ValueError(f"unknown LLM API {self.api!r}; use auto, chat-completions or responses")

    @property
    def reasoning(self) -> bool:
        return is_reasoning_model(self.model)

    @property
    def local(self) -> bool:
        return bool(self.base_url) and "openai.com" not in self.base_url

    def client(self) -> AsyncOpenAI:
        """A client for this spec. A local endpoint never inherits the
        environment's proxies or OpenAI key."""
        # 1. Preserve each provider's credentials, proxy and retry policy.
        if self.local:
            client = AsyncOpenAI(api_key=os.getenv(self.api_key_env or "", "") or "ollama",
                               base_url=self.base_url, timeout=REQUEST_TIMEOUT,
                               max_retries=0, http_client=httpx.AsyncClient(trust_env=False))
        else:
            client = AsyncOpenAI(api_key=os.getenv(self.api_key_env or "OPENAI_API_KEY"),
                           base_url=self.base_url or OPENAI_URL, timeout=REQUEST_TIMEOUT)
        # 2. Close both native and adapted clients in the episode's own loop.
        _OPEN_CLIENTS.append(client)
        # Native forced-tool calls also respect an explicit harness API choice.
        # Auto leaves the agent's endpoint-based policy intact.
        if self.api != "auto":
            client._ami_tool_api = "responses" if self.api == "responses" else "chat"
        # 3. Adapt only clients explicitly configured for the Responses transport.
        if self.api == "responses":
            from .responses import use_responses
            return use_responses(client)
        return client

    def call_kwargs(self) -> Dict[str, Any]:
        if self.reasoning:
            kwargs: Dict[str, Any] = {}
            if self.reasoning_effort:
                kwargs["reasoning_effort"] = self.reasoning_effort
            if self.max_tokens:
                kwargs["max_completion_tokens"] = self.max_tokens
            return kwargs
        kwargs = {"temperature": self.temperature}
        if self.max_tokens:
            kwargs["max_tokens"] = self.max_tokens
        return kwargs

    def ua_config(self) -> UAClientConfig:
        """Pass the phase's output budget through both UA model-family paths."""
        return UAClientConfig(client=self.client(), model=self.model,
                              base_url=self.base_url or OPENAI_URL,
                              temperature=self.temperature,
                              reasoning_effort=self.reasoning_effort if self.reasoning else None,
                              max_completion_tokens=self.max_tokens if self.reasoning else None,
                              max_tokens=None if self.reasoning else self.max_tokens)

    def isa_config(self) -> ISAClientConfig:
        return ISAClientConfig(client=self.client(), model=self.model,
                               base_url=self.base_url or OPENAI_URL,
                               temperature=self.temperature,
                               reasoning_effort=self.reasoning_effort if self.reasoning else None,
                               max_tokens=None if self.reasoning else self.max_tokens,
                               max_completion_tokens=self.max_tokens if self.reasoning else None)

    def label(self) -> str:
        return self.model + (f"@{self.reasoning_effort}" if self.reasoning and
                             self.reasoning_effort else "")


# The agents' own defaults (`agents.yaml`), so a variant names only what it changes.
DEFAULTS: Dict[str, ModelSpec] = {
    "segmentation": ModelSpec("gpt-5-mini", reasoning_effort="low"),
    "structuring": ModelSpec("gpt-5-mini", reasoning_effort="medium"),
    "planning.explicit": ModelSpec("gpt-5-nano", reasoning_effort="low"),
    "planning.general": ModelSpec("gpt-5-mini", reasoning_effort="medium"),
    "profiling": ModelSpec("gpt-5-nano", reasoning_effort="low"),
    "guarding": ModelSpec("gpt-5-nano", reasoning_effort="low"),
    "response": ModelSpec("gpt-5-mini", reasoning_effort="low"),
    "judge": ModelSpec("gpt-4o-mini", temperature=0.5),
}


@dataclass(frozen=True)
class Variant:
    """A name, one model spec per step, and the steps' prompt variants.

    `prompts` maps a step to the axes of its prompt construction that differ from
    the default (`ami_agents/shared/utils/prompt_variants.py`): `{"structuring":
    {"constraint": "schema"}}`. Empty for a variant that changes none."""

    name: str
    specs: Dict[str, ModelSpec] = field(default_factory=dict)
    prompts: Dict[str, Dict[str, str]] = field(default_factory=dict)

    def __getitem__(self, step: str) -> ModelSpec:
        return self.specs[step]

    def as_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "name": self.name,
            "steps": {step: {k: v for k, v in asdict(spec).items() if v is not None}
                      for step, spec in self.specs.items()}}
        # The non-default choices, only when there are some (what `key` hashes).
        if self.prompts:
            out["prompt_variants"] = self.prompts
        # The whole selection, every axis, defaults written out: what the run is
        # recorded (and its reports headed) as having used. Not part of `key`.
        out["prompt_selection"] = prompt_variants.full_selection(self.prompts)
        return out

    def key(self, *steps: str) -> str:
        """A short hash of the specs and prompt variants of ``steps`` -- what a
        cached result of those steps depends on. A step's prompt variants are in
        the hash only when it has some, so the keys of runs made before prompt
        variants existed still match."""
        blob = {s: asdict(self.specs[s]) for s in steps}
        prompts = {s: self.prompts[s] for s in steps if s in self.prompts}
        if prompts:
            blob["prompt_variants"] = prompts
        return hashlib.sha1(json.dumps(blob, sort_keys=True).encode()).hexdigest()[:12]


# --------------------------------------------------------------------------
# Reading a variant
# --------------------------------------------------------------------------

def _spec(raw: Any, default: ModelSpec,
          providers: Optional[Dict[str, Dict[str, Any]]] = None) -> ModelSpec:
    """One step's spec from its YAML entry: ``default`` when the step is not
    named, a bare model name, or a mapping. A mapping's `provider` fills in
    `base_url` / `api_key_env` the entry does not give itself; an unknown
    provider is an error, so a typo never silently runs on OpenAI."""
    # 1. Unnamed, or just a model name.
    if raw is None:
        return default
    if isinstance(raw, str):
        return ModelSpec(raw)

    # 2. The provider's endpoint under the entry's own fields.
    fields = dict(raw)
    provider = fields.pop("provider", None)
    if provider is not None:
        known_providers = {**PROVIDERS, **(providers or {})}
        if provider not in known_providers:
            raise ValueError(f"unknown provider {provider!r}; known: "
                             f"{', '.join(sorted(known_providers))}")
        fields = {**(known_providers[provider] or {}), **fields}

    # 3. Only ModelSpec's own fields; anything else in the entry is ignored.
    known = {k: fields[k] for k in ModelSpec.__dataclass_fields__ if k in fields}
    return ModelSpec(**known)


def variant_from_dict(raw: Dict[str, Any], name: Optional[str] = None) -> Variant:
    """A variant from its YAML mapping; unnamed steps take the defaults, and
    unnamed profiling / guarding the variant's planning.explicit spec. The
    steps are read from `models:` when the mapping has one (a harness config),
    else from the top level; `providers:` names the endpoints they may use."""
    # 1. Where the steps are, and the endpoints they may name.
    steps = raw.get("models") if isinstance(raw.get("models"), dict) else raw
    providers = raw.get("providers") or {}
    planning = steps.get("planning") or {}
    planning = planning if isinstance(planning, dict) else {}
    given = {
        "segmentation": steps.get("segmentation"),
        "structuring": steps.get("structuring"),
        "planning.explicit": planning.get("explicit"),
        "planning.general": planning.get("general"),
        "profiling": steps.get("profiling"),
        "guarding": steps.get("guarding"),
        "response": steps.get("response"),
        "judge": steps.get("judge"),
    }

    # 2. Each step's spec; profiling and guarding default to planning.explicit
    #    as resolved here, not to its global default.
    specs: Dict[str, ModelSpec] = {}
    for step in STEPS:
        default = specs["planning.explicit"] if step in INHERIT_EXPLICIT else DEFAULTS[step]
        specs[step] = _spec(given[step], default, providers)

    # 3. The prompt variants, checked against what the steps declare (a typo is an
    #    error here, not a run on the defaults) and cut to what differs from them.
    prompts = prompt_variants.normalize(raw.get("prompt_variants"))
    return Variant(name=str(name or raw.get("name") or "default"), specs=specs,
                   prompts=prompts)


def load_variant(path: Optional[str], *, api: Optional[str] = None,
                 prefix: str = "") -> Variant:
    """Load a variant; an explicit API override replaces every phase's transport, and a
    ``prefix`` (``--out-prefix``, e.g. ``rerun.``) is put before its name, so the run's
    records go to ``<out>/<prefix><name>/`` and never into the original run's folder."""
    # 1. Keep legacy files and unnamed variants on their existing model defaults.
    raw = (yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}) if path else {}
    variant = variant_from_dict(raw, raw.get("name") or (Path(path).stem if path else "default"))
    # 2. Apply the CLI override to the resolved specs, including inherited phases.
    if api is not None:
        variant = replace(variant, specs={step: replace(spec, api=api)
                                          for step, spec in variant.specs.items()})
    # 3. The output prefix: the name is the folder's, everywhere (record, run.json, stats).
    if prefix:
        variant = replace(variant, name=prefix + variant.name)
    return variant


def with_step(variant: Variant, step: str, spec: ModelSpec, name: str) -> Variant:
    """``variant`` with one step's spec replaced (for sweeps)."""
    return replace(variant, name=name, specs={**variant.specs, step: spec})
