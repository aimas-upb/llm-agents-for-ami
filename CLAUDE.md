# CLAUDE.md — AI-coding guidance for this repository

This file is loaded automatically by Claude Code (and other Claude-based
agents) when opening this repo. It is also the source of truth that
`.github/copilot-instructions.md` mirrors for GitHub Copilot. Keep both
files in sync.

The audience is an AI coding agent (Claude / Copilot / Cursor / Cody)
about to make a change in this codebase. The goal is for that agent to
match the conventions the human team has already settled on.

---

## 1. What this project is

**AmI HMAS** — Hybrid agents (deterministic state machines + LLM injection
points) that drive smart-home environments expressed as W3C WoT / HMAS
hypermedia. Three SPADE agents (XMPP):

| Agent | Role | LLM use |
|---|---|---|
| `UserAssistant` | NL <-> intents, plan summarisation, plan confirmation, plan execution, signifier recording | NLU + NLG |
| `InteractionSolver` | Receives goal requests; gathers context from EnvExplorer; produces a Behavior-Tree JSON IR plan | LLM-backed BT planner (`AsyncBTPlanner`) |
| `EnvExplorer` | Discovers HMAS environment, exposes capabilities/state, hosts the Signifier (Experience) Engine | None |

Plans are Behavior Trees encoded as JSON IR; executed by `IRExecutor` via the
Yggdrasil HMAS integration engine.

The project targets the **EMAS / AAMAS 2026 demo** (deadline 2026-05-15).
See `paper/` and `README.md` for paper context.

## 2. Repo layout (canonical)

```
ami_agents/
├── main.py                       # Orchestrator — boots all 3 agents
├── config/
│   ├── agents.yaml               # All agent + LLM + timeout config (env-var substituted)
│   └── environment.yaml          # Yggdrasil/HA URLs, demo environments
├── agents/
│   ├── user_assistant/
│   │   ├── user_assistant_agent.py   # Slim Agent class — state + behaviour registration
│   │   ├── behaviours/               # SPADE Behaviours (one per inbound message type / task)
│   │   ├── utils/                    # Pure helpers (json_io, plan, llm_client)
│   │   ├── models.py                 # Intent, ConversationState, ConversationPhase
│   │   └── prompts.py                # System prompts (NLU / NLG)
│   ├── env_explorer/
│   │   ├── env_explorer_agent.py     # Slim Agent class
│   │   ├── behaviors/                # One Behaviour per request type (cap, state, sig_match, ...)
│   │   ├── utils/                    # Pure helpers
│   │   └── experience/               # Memory-engine bootstrap (MemoryStore, SHACL tools)
│   └── interaction_solver/
│       ├── interaction_solver_agent.py  # Slim Agent class — RPC wrapper + state
│       ├── behaviours/               # GoalRequest, EnvironmentReady, PlanningWorkflow,
│       │                             # Explicit/Incomplete/AmbiguousGoalPlanning,
│       │                             # EnvContextQuery, BTPlanGeneration
│       └── utils/                    # plan_envelope, signifier_memory, llm_client, ...
├── bt_planning/
│   ├── planning/bt_planner.py    # AsyncBTPlanner — the LLM-backed BT generator
│   ├── execution/ir_executor.py  # Tick-based BT executor
│   └── nodes/                    # BT node implementations (HTTP, action, etc.)
├── environment/
│   ├── connection/hmas_client.py
│   └── integration/integration_engine.py   # YggdrasilIntegration
└── shared/
    ├── models/                  # Message, plan, environment models
    ├── protocols/               # IAgent, ILLMService
    ├── memory/                  # Memory engine: GoalSignifier, MemoryStore (exact keys), SHACL
    ├── community/               # Cross-environment signifier-sharing client
    └── utils/                   # logger, spade_rpc, demo_log, goal_signifiers, ...
```

## 3. Conventions you MUST follow

### 3.1 Agent package shape

Every agent lives in `ami_agents/agents/<name>/` with this structure:

```
agent.py            # ~150 LoC. ONLY: state, lifecycle, send_message, RPC wrappers.
behaviours/         # One Behaviour per inbound message type; OneShot sub-behaviours
                    # for discrete tasks ("querying X is a behaviour").
utils/              # Pure helpers — no SPADE imports here, just functions/dataclasses.
models.py           # Dataclasses / enums for the agent's domain (intents, state, ...).
prompts.py          # LLM system prompts (string constants only).
```

The agent class is a **state holder + behaviour registrar**. It does NOT
contain orchestration logic. If you find a method on the agent class that
runs a multi-step workflow, hoist it into a Behaviour (most likely a
`OneShotBehaviour` spawned from a parent `CyclicBehaviour`).

### 3.2 Behaviour decomposition rule

Project-wide guidance from the team lead (Alex Sorici):

> All "todos" an agent has must be encapsulated in Behaviours, especially
> when handling one request is independent of another.

Concretely:
- One CyclicBehaviour per inbound SPADE message type, gated by a `Template`.
- For multi-step request handling, the entry behaviour parses the request
  and spawns a `PlanningWorkflowBehaviour` (or similar) per request.
- Each discrete sub-task (querying EnvExplorer, asking the community,
  generating a plan) is its own `OneShotBehaviour`. Spawn with
  `agent.add_behaviour(...)`, await with `await behaviour.join()`.
- Do NOT add helper methods like `_generate_plan` or `_gather_context`
  on the agent class — those belong in a behaviour or a utils module.

### 3.3 Configuration

All agent/LLM/timeout config lives in `ami_agents/config/agents.yaml`.
Rules:
- Only add a yaml key if Python code actually reads it. Dead config
  rots.
- Every key supports env-var substitution: `"${VAR:-default}"`.
- Read with `config.get("section", {}).get("subkey", DEFAULT)`. Define
  the `DEFAULT` as a module-level constant so unit tests stay self-contained.
- Never hardcode timeouts/URLs/models inside agents — push them to yaml.

### 3.4 Comments — COMMENT CODE BLOCKS

The team lead reviews code by reading it. Code that is not commented by block
is not finished. This applies to every file you create **and every function you
touch** in an existing file, including tests and code you only extend:

- **Module docstring**: what the module is for, and its flow, walked through one
  concrete example where the flow is not obvious.
- **Every function / method docstring**: what it returns, in which cases, and
  why it exists.
- **Every major block inside a function** gets a short comment heading it,
  saying what the block does and why — numbered (`# 1. ...`, `# 2. ...`) when
  the blocks are a sequence of steps. A function of more than ~10 lines with
  no block comments is not done.
- **Section separators** (`# -- name ----`) between groups of functions.
- Comments say *why*, not a restatement of the code.

Write the comments while writing the code, not afterwards and not on request.
Before reporting a change as done, re-read every function you added or edited
and check each block has its comment.

### 3.5 Logging

Use `LoggerFactory.get_logger(name, logging_config)` from
`ami_agents.shared.utils.logger`. Each agent constructs its logger in
`__init__` from the merged logging config that `main.py` passes in.

For demo-friendly lines, wrap the format string with
`from ami_agents.shared.utils.demo_log import demo` — these are flagged
in the live demo log filter.

Do not use `print()` inside `ami_agents/`. (Tests under `tests/` may
keep `print()` for now.)

### 3.6 Inter-agent messages

All inter-agent traffic uses the `MessageType` enum from
`ami_agents.shared.models.messages`. Send replies that reuse the
correlation ID (`META_CORRELATION_ID`) and thread of the original
message — `rpc_call` / `rpc_call_response` in
`ami_agents.shared.utils.spade_rpc` handle this.

Request-type taxonomy (also listed in `agents.yaml > request_types`):
`ENV_CAPABILITIES, ENV_STATE, GOAL_REQUEST, PLAN_MANAGEMENT, PREFERENCE_MANAGEMENT`.

### 3.7 LLM clients

There are two LLM clients (UA and ISA), both built by their respective
`utils/llm_client.py:build_llm_client(config)` returning an
`LLMClientConfig` dataclass. Both honour:
- `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` env vars
- Reasoning models (model name starting with `o`) — strip `temperature`,
  use `max_completion_tokens` instead of `max_tokens`, default
  `reasoning_effort=high`, longer `timeout`.
- The ISA's variant additionally honours `planning.llm_planning.*` overrides.

If you add a new agent that needs an LLM, copy this pattern; do NOT
re-implement client construction inline.

A call that forces a tool (the BT planner's `generate_behavior_tree`) goes
through `shared/utils/llm_tool_call.py:ToolCallSession`: the Responses API
on api.openai.com (newer models reject tools + `reasoning_effort` on Chat
Completions), Chat Completions on any other endpoint (for example Ollama).
Count tokens on both `AsyncCompletions.create` and `AsyncResponses.create`.

### 3.8 Memory (signifiers)

Goals are remembered under an exact key built by
`shared/utils/goal_signifiers.py:signifier_key` (kinds: `explicit`,
`incomplete`, `incomplete_text`, `ambiguous`). The same function is used by
the UA (recording) and the ISA (recall), so the two cannot drift.

Only successful plans are recorded:
- explicit / incomplete: only when an LLM made the plan (`llm: true` on the
  plan entry); the whole tree is stored and replayed on an exact hit;
- ambiguous: always; the context snapshot (taken before the plan's first
  tick) and the affordances the plan used are stored, and given to the
  planner as signifier hints on an exact hit;
- never a plan replayed from memory (`source: "memory"`).

```
UA      PlanExecutionBehaviour.on_start -> snapshot (ambiguous entries)
UA      on success -> SIGNIFIER_RECORD_EXECUTION_REQUEST {signifier} -> EnvExplorer
ISA     before an LLM call -> SIGNIFIER_MATCH_REQUEST {kind, key} -> EnvExplorer,
        then the community memory on a miss
```

If you touch the key fields, change them only in `signifier_key`.

## 4. Workflows

### 4.1 Environment

**Always run Python via the `ami` conda env:**

```bash
conda run -n ami-agents python ...
conda run -n ami-agents pip install ...
conda run -n ami-agents pytest ...
```

If `conda` is not on PATH, the user's repo-local `ami-agents` env exists at
`~/miniconda3/envs/ami-agents` — do not pip-install into the system Python.

### 4.2 Tests

```bash
conda run -n ami-agents pytest tests/unit -q          # ~165 tests, ~1s
conda run -n ami-agents pytest tests/integration -q   # needs OPENAI_API_KEY
conda run -n ami-agents pytest tests/e2e -q           # needs full SPADE/HA stack
```

Target: **all unit tests must stay green** before opening a PR.
Integration / e2e require live services (XMPP server, HomeAssistant,
Yggdrasil, OPENAI_API_KEY).

### 4.3 Live demo (full stack)

Bring-up sequence is documented in `docs/installation.md` and
`docs/demo.md`. The local-dev XMPP server is **Prosody** (NOT
pyjabber — pyjabber's STARTTLS handshake is broken with
slixmpp). See `~/prosody-config/prosody.cfg.lua` for the dev config.

Sequenced demo runs:
```bash
conda run -n ami-agents python tests/manual_test_full_flow_plan.py --sequence 3 --clear-signifiers
```

### 4.4 Branching / commits

- Default branch: `master`. Feature branches: `feature/<topic>`.
- Demo / paper branches: `emas2026`, `aamas2026demo` — read-only for
  most work; PR into `master` then cherry-pick if needed.
- Commit messages: imperative mood, `Refactor X into ...` /
  `Fix Y in ...`.
- **Do NOT add `Co-Authored-By: Claude` or any AI-attribution trailer**
  to commits in this repo unless the human author explicitly asks.
- Squash-merge convention for PRs (the repo's PR template).

## 5. Things to never do

1. **Never bypass the conda env.** `python` / `pip` outside `conda run -n ami-agents`
   will install into the wrong place.
2. **Never add SPADE behaviour logic as helper methods on the Agent class.**
   See §3.1 — hoist into `behaviours/`.
3. **Never hardcode model / timeout / URL inside an agent.** Push to
   `config/agents.yaml` (with env-var substitution).
4. **Never add yaml config keys that no Python code reads.** Dead
   config misleads. Audit with
   `grep -rn "<key>" ami_agents --include="*.py"` before adding.
5. **Never use `--no-verify` / `--no-gpg-sign` on commits** unless the
   human asks.
6. **Never force-push to `master`, `emas2026`, or `aamas2026demo`.**
7. **Never call `print()` inside `ami_agents/`.** Use the logger.
8. **Never build a signifier key outside `signifier_key`**
   (`shared/utils/goal_signifiers.py`). Recording and recall must use the
   same key (§3.8).
9. **Never launch a long-running or paid job yourself.** Print the exact
   command line and let the human run it. See §5.1.
10. **Never leave a function you wrote or edited without its docstring and
    block comments.** See §3.4.

### 5.1 Long-running and paid jobs — hand over the command

Do not start, on your own initiative, anything that runs for minutes,
bills an API, or drives the full stack. This includes:

- benchmark / evaluation sweeps (e.g.
  `tests/simuhome/eval_atomic_segmentation.py`) — every episode is a paid
  LLM call;
- `tests/integration` and `tests/e2e` suites;
- sequenced demo runs (`tests/manual_test_full_flow_plan.py`);
- anything backgrounded to outlive a single tool call.

**Instead**: print the exact command, copy-pasteable, with the flags you
would have used, and say what it costs (call count / rough wall clock).
Then stop and wait. Example:

```bash
# 600 LLM calls, ~10 min at concurrency 12
conda run -n ami-agents python tests/simuhome/eval_atomic_segmentation.py \
    --concurrency 12 --out tests/simuhome/results/atomic_seg/
```

Short read-only checks are fine without asking: unit tests, `--help`,
a single-episode smoke run (`--limit 1`), parsing result files already
on disk.

Having just written or fixed the code is NOT a reason to run the full
job "to verify" — that is exactly when to hand the command over.
Approval for one run does not carry over to the next run.

## 6. Where to look first when …

| Task | Start at |
|---|---|
| Add a new inter-agent message type | `ami_agents/shared/models/messages.py` enum, then add a Behaviour for it on the receiving agent |
| Add a new LLM-driven step | Copy the `BTPlanGenerationBehaviour` pattern (`OneShotBehaviour`, takes the LLM client/config from `self.agent`) |
| Tweak NLU/NLG prompts | `ami_agents/agents/user_assistant/prompts.py` |
| Tweak BT planner prompts | `ami_agents/bt_planning/planning/prompts.py` |
| Vary how a step builds its call (context format, prompt, output schema, decoding, reply repair) for an experiment | Registry `ami_agents/shared/utils/prompt_variants.py`; the structuring step's options in `ami_agents/agents/user_assistant/utils/goal_structuring_variants.py`. Selected by `prompt_variants:` in `agents.yaml` or in a harness variant file; add an option as one function registered on its axis. The `context` option's name is the prompt's version (`text`; `json` = v1, rules in the text's words; `json_v2` = rules in the JSON's keys); never edit a shipped version's text, add a new option. `decoding: iri_trie` is GENRE-style trie-constrained decoding of the IRI slots (`utils/iri_trie.py`, Ollama only); `decoding: genre` is GENRE itself, a logits mask and beam search in a Hugging Face model served by `tests/simuhome/bench/genre_server.py` (`utils/genre_decoding.py`: the IRI trie inside values, a JSON-validity automaton elsewhere so a `null` cannot lead into a comment; cluster job with `GENRE_MODEL_DIR`, see `tests/homebench/prompt-variants.md` arm H); `decoding: iri_trie_v2` and `genre_v2` add abstention: a device kind of the ontology the room lacks is reported missing (`unmatched_device`) instead of replaced by the room's nearest device (`utils/abstention.py`), and `genre_v2` also forbids a `null` exit for room/device/action slots, holds JSON keys to the free answer's, and closes a thinking cut at the token cap; `decoding: xgrammar` (prototype) is the same constraint as one context-free grammar of the home, compiled and run by XGrammar through the same server (`utils/xgrammar_decoding.py`, `work/reports/xgrammar_analiza.md`); `python -m tests.homebench.decoding_report` draws its step-by-step trace for one episode. Reports open with the run's configuration (`tests/simuhome/bench/run_config.py`). See `tests/homebench/prompt-variants.md` |
| Change a timeout | `ami_agents/config/agents.yaml > timeouts:` |
| Add a config-driven feature | yaml key + `LLMClientConfig`-style dataclass in `utils/` |
| Add a new BT node type | Define the `py_trees` node in `ami_agents/bt_planning/nodes/`, then `register_node_type(...)` in `nodes/registry.py` (compile + validate). Custom compute logic goes through a named op in `compute_node.py` — never embed code in the IR (keeps it JSON-serialisable for cross-agent transport, issue #22) |
| Wire a new HA entity into the demo | `ami_agents/environment/integration/HomeAssistant/` + `config/environment.yaml` |
| Run a single sequence end-to-end | `tests/manual_test_full_flow_plan.py --sequence <N>` |
