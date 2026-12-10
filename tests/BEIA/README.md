# BEIA automation benchmark

Six home-automation rules for the BEIA living lab, given to the AmI HMAS agents in plain English. Each rule is a standing one: "whenever the garage AC turns on, close the garage window". For each rule, the benchmark checks the plan the agents produce in two ways:

- **statically**, against the facts a correct plan must have: what it reads, what it does, what it must never do, and whether it keeps watching;
- **behaviourally**, by running the plan in a simulated BEIA lab on a sped-up clock, triggering the rule's condition, and checking that the devices respond.

```
 request ──► AmI HMAS agents ──► plan ──► static check (ground-truth facts)
                                   │
                                   └─► runs on HASP ──► BEIA simulator ──► stimuli on the simulated clock
                                                                            ──► device assertions
```

## Contents

- [Setup](#setup)
- [The test cases](#the-test-cases)
- [Evaluation options](#evaluation-options)
- [Running the tests](#running-the-tests)
- [Results](#results)
- [Which LLMs are used](#which-llms-are-used)
- [The demo viewer](#the-demo-viewer): chat with the lab, or replay the six requests, in a web page
- [Troubleshooting](docs/troubleshooting.md)

More detail:
- [docs/test-cases.md](docs/test-cases.md): every case, its ground truth and its timeline.
- [docs/evaluation.md](docs/evaluation.md): how the checks work, the simulated clock, the results format, adding a case.
- [docs/demo-viewer.md](docs/demo-viewer.md): starting and operating the demo viewer on this lab.

## Setup

The benchmark runs the AmI HMAS agents against a Home Assistant instance served through HASP, with the BEIA simulator playing the lab's devices. Most of the setup is the general AmI HMAS setup; this section links to it and adds only what is specific to this benchmark.

### 1. AmI HMAS and its agents

Follow [docs/installation.md](../../docs/installation.md):
- [Step 1](../../docs/installation.md#step-1--clone-the-repository) and [Step 2](../../docs/installation.md#step-2--python-environment): the repository and the `ami-agents` Python environment;
- [Step 4](../../docs/installation.md#step-4--xmpp-server): Prosody, with the agent accounts.

The `.env` file and `agents.yaml` are described in [docs/configuration.md](../../docs/configuration.md). The benchmark needs `OPENAI_API_KEY` and the agents' XMPP passwords there.

### 2. Home Assistant and HASP

Follow [docs/installation.md](../../docs/installation.md):
- [Step 3a](../../docs/installation.md#3a-run-home-assistant-docker): Home Assistant in Docker;
- [Step 3d](../../docs/installation.md#3d-configure-and-start-hasp): HASP's requirements, its settings and how to start it.

The [HASP README](../../ami_agents/environment/integration/HomeAssistant/README.md) has the details, including [semantic typing](../../ami_agents/environment/integration/HomeAssistant/README.md#semantic-typing-homeont--saref) (what a home file like `homelab.yaml` adds) and [the home's clock](../../ami_agents/environment/integration/HomeAssistant/README.md#the-homes-clock-get-_clock) (`GET /_clock`).

Leave out Step 3b–3c (the Virtual Components home): this benchmark uses the BEIA simulator instead.

### 3. The BEIA simulator

The simulator is a separate project: [beia-living-lab-simulator](https://github.com/aimas-upb/beia-living-lab-simulator). Install it, add its Home Assistant package, and run it as its README describes.

Then check in Home Assistant that it provides what the benchmark needs:
- the five areas `peroni_22`, `garaj`, `telemetrie`, `invertoare` and `solaredge`, with their devices;
- `climate.lg_garaj_hvac` (the garage air conditioner, made by the simulator's Home Assistant package);
- `sensor.sim_time` ticking (the simulated clock).

### 4. Specific to this benchmark

- **The test user's XMPP account.** The benchmark talks to the agents as `orchestrator@localhost`, with the password in `SPADE_PASSWORD`:
  ```bash
  sudo prosodyctl register orchestrator localhost <SPADE_PASSWORD>
  ```
  To use another existing account, set `E2E_RUNNER_JID`.
- **HASP settings for this home.** These are the benchmark's defaults; set them in the terminal that starts HASP, if you start it yourself:

  | Variable | Value |
  |---|---|
  | `AREAS` | `peroni_22,garaj,telemetrie,invertoare,solaredge` |
  | `SEMANTIC_CONFIG` | `ami_agents/environment/integration/HomeAssistant/homelab.yaml` (absolute path) |
  | `CLOCK_ENTITY` | `sensor.sim_time` |

  With HASP running, `curl -s http://localhost:8080/_clock` must return `{"now": ...}`.
- **Optional:** `UA_GOAL_REQUEST_TIMEOUT` in `.env` (seconds, default 60). It sets how long the assistant waits for a plan. Raise it, for example to 180, if a case times out while being planned.

## The test cases

| Id | Name | Request | Kind |
|---|---|---|---|
| A1 | `A1_purifier_pm25_hold` | Whenever PM2.5 in the garage stays above 25 µg/m³ for 5 minutes, turn the Blue Air purifier up to full speed, and whenever it has stayed below 12 µg/m³ for 10 minutes, put it back on Auto. | maintenance |
| A2 | `A2_purifier_solar_surplus` | Whenever the SolarEdge system is exporting power to the grid and the garage PM2.5 is above 25 µg/m³, set the Blue Air purifier to full speed. | triggered, recurring |
| A3 | `A3_solaredge_grid_alert` | Alert me whenever the SolarEdge meter shows more than 2 kW imported from the grid or more than 2 kW exported to it. | monitoring, alert |
| A4 | `A4_close_window_when_ac_starts` | Whenever the garage air conditioner turns on, close the garage window. | triggered, recurring |
| A5 | `A5_garage_humidity_band` | Keep the garage humidity between 60% and 65%: when the weather station reads above 65%, turn on the Blue Air dehumidifier, and turn it off when the humidity falls below 60%. | maintenance |
| A6 | `A6_ac_above_26` | Whenever it gets warmer than 26 degrees in the garage, turn on the AC and set it to 21 degrees. | triggered, recurring |

Each case's ground truth, simulator timeline and design notes are in [docs/test-cases.md](docs/test-cases.md).

## Evaluation options

| Run | What it does | Needs running | Cost |
|---|---|---|---|
| **Unit** | checks the scorer against hand-written correct plans and planted mistakes | nothing | free, seconds |
| **Static** (`--static-only`) | the agents propose a plan for each case; it is scored against the case's ground truth, then declined, so no device moves | XMPP, Home Assistant, HASP, the simulator | about 2–5 LLM calls per case |
| **Full** (default) | static, then the plan is confirmed and runs; the simulator triggers the rule's condition and the device states are checked | the same | the same LLM calls, plus up to about 30 minutes for all six cases |

- `--behaviour-anyway`: in a full run, a plan that fails the static check normally skips the behavioural one. This flag runs it anyway.
- `--results <file>`: where the results go (default `tests/BEIA/results/beia-<timestamp>.jsonl`).

How each check works is in [docs/evaluation.md](docs/evaluation.md).

## Running the tests

### Before each run

Each of these must be up. Start them in this order:

| Service | Check |
|---|---|
| Prosody (XMPP) | `ss -ltn \| grep :5222` |
| MQTT broker | `ss -ltn \| grep :1883` |
| Home Assistant | http://localhost:8123 opens |
| The BEIA simulator | `sensor.sim_time` changes in Home Assistant |
| **HASP, on port 8080** | either pass `--manage-hasp` (the runner starts HASP and stops it at the end), or start it yourself with the settings in [Setup §4](#4-specific-to-this-benchmark), then `curl -s http://localhost:8080/workspaces/garaj/artifacts` answers |

### The terminal's settings

In the terminal that runs the tests, from the repository root:

```bash
cd ami_agents/environment/integration/HomeAssistant && source prepare-adapter-env.sh && cd -
export AREAS="peroni_22,garaj,telemetrie,invertoare,solaredge"
export SEMANTIC_CONFIG="$PWD/ami_agents/environment/integration/HomeAssistant/homelab.yaml"
export CLOCK_ENTITY="sensor.sim_time"
```

`prepare-adapter-env.sh` holds the Home Assistant URL and token (see [installation Step 3d](../../docs/installation.md#3d-configure-and-start-hasp)). The three exports set this benchmark's home.

### Commands

From the repository root. Leave out `--manage-hasp` if HASP is already running.

```bash
# Unit tests (no services)
conda run -n ami-agents pytest tests/unit/test_beia_ground_truth.py -q

# One case, static check only
conda run --no-capture-output -n ami-agents python tests/BEIA/run_cases.py --static-only --manage-hasp \
    --case-name A4_close_window_when_ac_starts

# All cases, static check only
conda run --no-capture-output -n ami-agents python tests/BEIA/run_cases.py --static-only --manage-hasp

# One case, full (static, then behaviour in the simulator)
conda run --no-capture-output -n ami-agents python tests/BEIA/run_cases.py --manage-hasp \
    --case-name A4_close_window_when_ac_starts

# All cases, full
conda run --no-capture-output -n ami-agents python tests/BEIA/run_cases.py --manage-hasp
```

A case can also be given by file: `--case tests/BEIA/cases/A4_close_window_when_ac_starts.json`. All options: `python tests/BEIA/run_cases.py --help`.

## Results

At the end the runner prints one line per case:

```
PASS A4_close_window_when_ac_starts   static=pass behaviour=not run (--static-only)
```

It also appends one JSON line per case to `tests/BEIA/results/beia-<timestamp>.jsonl`. Each line holds:
- `passed`;
- `static`: each fact, and `missing` for what the plan lacks;
- `behaviour` and `assertions`;
- `plan`: the plan the agents proposed;
- `transcript`;
- `model_name`, `llm_calls`, `input_tokens`, `output_tokens`, `duration_seconds`.

Print the plan of a results file's first case:

```bash
python3 -c "import json,sys; r=json.loads(open(sys.argv[1]).readline()); print(json.dumps(json.loads(r['plan']), indent=1))" \
    tests/BEIA/results/beia-<timestamp>.jsonl
```

Re-score saved plans after changing a ground truth. This needs no agents and no LLM:

```bash
conda run -n ami-agents python tests/BEIA/score_plans.py tests/BEIA/results/beia-<timestamp>.jsonl
```

## Which LLMs are used

Each agent's tasks name their models in `ami_agents/config/agents.yaml` (see [docs/configuration.md](../../docs/configuration.md)). At start, the runner logs one line per task, for example:

```
LLM interaction_solver.llm_planning: model=gpt-6-luna reasoning_effort=low
```

`OPENAI_MODEL` and `OPENAI_REASONING_EFFORT`, when set, override every task. `OPENAI_BASE_URL` points every agent at another OpenAI-compatible endpoint.

## The demo viewer

The demo viewer (`demo_viewer/`) is a web page for the same lab. It offers:
- **live chat** with the agents, where you answer their questions and approve their plans;
- a **sequence** mode, which sends the six requests above in order and accepts every plan.

The page shows the lab's Home Assistant dashboard, the chat, and a log of each request's results: segmentation, goal structure and final plans. It also opens the lab's knowledge graph from its platform root.

It needs the same services as the benchmark ([Before each run](#before-each-run)), plus one XMPP account for itself. Then:

```bash
conda run --no-capture-output -n ami-agents python demo_viewer/server.py --profile beia
# open http://localhost:8765/demo
```

How to start it, and everything it shows, is in [docs/demo-viewer.md](docs/demo-viewer.md).

## Files in this folder

| File | What it is |
|---|---|
| `cases/A*.json` | the six cases: request, ground truth, initial state, simulator timeline |
| `run_cases.py` | the runner |
| `harness.py` | starts HASP, the agents and the test user |
| `ground_truth.py` | the static scorer |
| `reference_plans.py` | a correct plan per case, used by the unit tests |
| `score_plans.py` | re-scores saved results |
| `results/` | the runs' results |
| `docs/` | the detailed pages linked above, including the demo viewer's ([docs/demo-viewer.md](docs/demo-viewer.md)) |
