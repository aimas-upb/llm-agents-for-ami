# The demo viewer on the BEIA living lab

The demo viewer is a web page for talking to the BEIA living lab through the AmI HMAS agents. It shows three panes side by side: the lab's Home Assistant dashboard, a chat with the assistant, and a results log of what the agents made of each request.

It has two modes:
- **Live chat** (default): you type requests. When the assistant asks a question or proposes a plan, you answer in the chat.
- **Sequence**: the viewer sends the six benchmark requests (A1–A6) one after the other. It accepts every proposed plan automatically.

Contents:
- [What must be running](#what-must-be-running)
- [Start the viewer](#start-the-viewer)
- [Live chat](#live-chat)
- [Run the sequence](#run-the-sequence)
- [The results log and the debug log](#the-results-log-and-the-debug-log)
- [The environment's knowledge graph](#the-environments-knowledge-graph)
- [Stop](#stop)
- [Other environments](#other-environments)
- [Troubleshooting](#troubleshooting)

## What must be running

The viewer starts only the three agents. Everything else must already be running, exactly as for the benchmark. Set it up once with the [README's Setup section](../README.md#setup), which links to:
- [docs/installation.md](../../../docs/installation.md):
  - [Step 1](../../../docs/installation.md#step-1--clone-the-repository) and [Step 2](../../../docs/installation.md#step-2--python-environment): the repository and the `ami-agents` Python environment;
  - [Step 3a](../../../docs/installation.md#3a-run-home-assistant-docker): Home Assistant;
  - [Step 3d](../../../docs/installation.md#3d-configure-and-start-hasp): HASP;
  - [Step 4](../../../docs/installation.md#step-4--xmpp-server): Prosody and the agent accounts;
- [docs/configuration.md](../../../docs/configuration.md): the `.env` file (`OPENAI_API_KEY`, the XMPP passwords) and `agents.yaml`;
- the [HASP README](../../../ami_agents/environment/integration/HomeAssistant/README.md): semantic typing and the home's clock;
- the [BEIA simulator](https://github.com/aimas-upb/beia-living-lab-simulator).

Prosody, the MQTT broker and Home Assistant are long-running services: Prosody starts at boot, and the broker and Home Assistant run as Docker containers. Check that they are up:

```bash
ss -ltn | grep -E ':5222|:1883|:8123'      # Prosody, MQTT, Home Assistant
```

Then start the two BEIA-specific processes, each in its own terminal, from the repository root.

**1. The BEIA simulator.** It needs the MQTT account it was set up with, and the Home Assistant token from `.env`:

```bash
cd ../BEIA-virtual        # your clone of beia-living-lab-simulator
python3 beia_virtual_lab.py --host localhost --username <mqtt user> --password <mqtt password> \
    --ha-url http://localhost:8123 --ha-token "$(grep '^HA_TOKEN=' ../llm-agents-for-ami/.env | cut -d= -f2-)"
```

Check that `sensor.sim_time` changes in Home Assistant.

**2. HASP, serving the BEIA lab on port 8080.** One command. `--profile beia` names the BEIA lab's HASP profile: the `hasp:` block of `ami_agents/environment/integration/HomeAssistant/beia.yaml`, with its areas, its clock and its port. Home Assistant's token comes from `.env`:

```bash
conda run --no-capture-output -n ami-agents \
    python ami_agents/environment/integration/HomeAssistant/hasp.py --profile beia
```

Add `--log-level debug` for more detail.

The profile overrides any `AREAS`, `SEMANTIC_CONFIG` or `CLOCK_ENTITY` set in the shell or in `.env`; those only supply defaults. HASP prints the settings it resolved on start. Check that it serves the BEIA areas:

```bash
curl -s http://localhost:8080/ | grep -o 'workspaces/[a-z0-9_]*'   # garaj, peroni_22, solaredge, ...
curl -s http://localhost:8080/_clock                               # {"now": ...}
```

**The viewer's XMPP account.** The viewer logs in with the account its profile names in `user_jid`. The `beia` profile names the one the benchmark already uses, `orchestrator@localhost`, so there is nothing to set. Don't run the viewer and the benchmark at the same time with the same account.

## Start the viewer

From the repository root, in a second terminal:

```bash
conda run --no-capture-output -n ami-agents python demo_viewer/server.py --profile beia
```

Then open http://localhost:8765/demo.

`--port` changes the port. `--profile` picks the environment; the drop-down in the header lets you change it later, while the agents are stopped.

Then, on the page:
1. **Log in to Home Assistant** in the left pane the first time. The viewer serves Home Assistant from its own address, so the login is remembered for http://localhost:8765.
2. Check the header badges. **Platform** (HASP) and **Home Assistant** must be green.
3. Optionally tick **Clear memory**. This empties the agents' memory of earlier plans, so every request is planned fresh rather than recalled.
4. Click **▶ Start agents**. The line under the header shows each step:
   - starting the three agents;
   - waiting for the agents to discover the environment (up to a few minutes);
   - warming up the agents' plan executor.

   The viewer is ready when the line says **Ready — BEIA living lab**.

If the start fails, the line says why. For example, "The platform root … does not answer" means HASP is not running.

## Live chat

Type a request and press Enter. For example:

> Whenever it gets warmer than 26 degrees in the garage, turn on the AC and set it to 21 degrees.

Your lines are blue, on the right; the assistant's are on the left, coloured by what they are:

| Colour | The assistant… | What you do |
|---|---|---|
| green | answers a question, or runs a plan that only reads | nothing |
| cyan, with **✓ Approve / ✗ Reject** | proposes a plan | click a button, or type `yes` / `no` |
| amber | asks a question (for example, which device you mean) | type the answer |
| red | can't plan the request, or something failed | rephrase, or check the debug log |
| violet | reports a plan finished, stopped or failed | nothing |

**Approving a plan.** A proposed plan waits for your answer for 10 minutes, then is assumed approved. The bar above the input says when a plan is waiting. While it waits, any other line you type goes to the plan too, and the assistant asks again for a yes or a no.

**Answering a question.** Your next line answers it. The assistant then plans the goal it asked about again, with your answer added: for example, "turn it off" plus "the garage AC" becomes the request *turn it off (the garage AC)*. To ask something else instead, click **Not answering** in the bar first.

Other goals in the same request that needed no question are planned and proposed as usual.

## Run the sequence

1. Click **📋 Sequence** in the header, then **▶ Run sequence**. The chat input is switched off.
2. The viewer sends the six benchmark requests in order (the `query` of each file in `tests/BEIA/cases/`).

For each request:
- the results log opens with a headline, for example **REQUEST 3/6 — "Alert me whenever …"**;
- the chat shows the request as your line;
- a proposed plan is answered `yes` at once. The chat marks it "(accepted automatically)";
- the request ends with an **END** line in the results log:
  - `plan accepted`;
  - or why no plan was produced, for example `no plan: clarification needed`;
  - or `no answer in time` after 5 minutes.

The next request starts only after the previous one has ended.

**■ Stop sequence** stops after the request in flight. Accepted plans keep running in the agents. The simulator drives the lab's devices as usual, and the plans act when their conditions hold; the Home Assistant pane shows the changes.

Each request costs the same LLM calls as one case of the benchmark's static run, about 2–5 calls. The whole sequence takes a few minutes.

## The results log and the debug log

The **Results log** pane shows only the results of handling each request:

| Entry | What it shows |
|---|---|
| headline | the request, as sent |
| Segmentation | how many atomic requests the utterance holds. When there are several, each gets a tag, **[GOAL I]**, **[GOAL II]**, …, and its type and text |
| Goal structure | per goal, with the same tag: its structure and, per sub-goal, how specific it is and what it acts on. **structure** unfolds the full JSON |
| Clarification asked | the question, tagged with its goal |
| Final plan | the summary put to you, then one **Plan tree** per goal, tagged, saying where it came from (LLM, planner or memory). **behaviour tree** unfolds it |
| END | how the request ended |

Everything else the agents log goes to the **debug log**, a file per start: `logs/demo_viewer/beia-<date>-<time>.log`. The footer shows its path. It holds the agents' full logs, including the prompts' results and the plan execution, at DEBUG level. Read it when a result needs explaining:

```bash
less logs/demo_viewer/beia-<date>-<time>.log
grep -n "\[SEGMENTATION\]\|\[GOAL\]\|Plan stored" logs/demo_viewer/beia-<date>-<time>.log
```

**Clear view** empties the results pane only; the file keeps everything.

## The environment's knowledge graph

Two header buttons open the lab's graph in a new tab, starting from its platform root (http://localhost:8080/):
- **KG (Turtle)** opens the platform root as HASP serves it. The browser shows the Turtle text, which a browser extension for RDF can make navigable.
- **KG explorer** opens the viewer's own explorer, which walks the graph node by node:
  - Each page shows one resource: its nodes, their types, and a table of their properties.
  - Green links lead to other resources of the platform. Following them goes from the platform to a workspace (for example `garaj`), to an artifact (for example the Blue Air purifier), to its affordances.
  - The breadcrumbs and **← Back** return along the way; **⌂ Platform root** starts over.
  - **Raw Turtle** shows the current resource as served.

The explorer only reads resources from the platform's own address.

## Plans

The **Plans** header button opens, in a new tab, every plan the assistant has seen since the agents were started:
- **Achievement** plans, the ones that finish, are grouped as **Running**, **Finalized** (completed, failed or cancelled) and **Rejected** (proposed, then refused by you).
- **Maintenance** plans keep watching: standing requests such as "whenever …" or "if … then …" with no end. A rejected one is listed here too, marked rejected.

Each plan shows when it was registered (for a rejected plan, when it was proposed), and a maintenance plan also shows when it last triggered: the last time one of its actions completed or it raised an alert. **what it does** unfolds the summary you were shown and the plan's behaviour tree. The page refreshes itself every 2 seconds. Starting the agents again empties it; after **■ Stop agents** it keeps showing the last run.

## Stop

**■ Stop agents** stops the agents, and with them any plans they are running. The debug log is closed.

To stop the viewer, press Ctrl+C in its terminal; this also stops the agents. Then stop HASP and the other services if you're done with them.

## Other environments

The viewer is configured per environment by a profile in `demo_viewer/profiles/`. `beia.yaml` holds this lab's settings:
- the platform root;
- the Home Assistant address;
- the simulated clock, read from HASP's `/_clock`;
- the confirmation windows;
- where the sequence's requests come from.

`lab308e.yaml` is the lab 308e profile. [demo_viewer/README.md](../../../demo_viewer/README.md) describes every profile key and how to add an environment.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| "The platform root … does not answer" | HASP is not running on port 8080. Start it as in [What must be running](#what-must-be-running). |
| The agents discover lab308 / lab308e devices, not the BEIA lab's | HASP was started without `--profile beia`, so it took `AREAS` and `SEMANTIC_CONFIG` from `.env` (lab308). Restart it as in [What must be running](#what-must-be-running), then stop and start the agents. |
| The start hangs at "Waiting for environment discovery" | HASP answers but the agents cannot read the lab. Check `curl -s http://localhost:8080/workspaces/garaj/artifacts`, then the debug log. |
| The start fails right after "Starting UserAssistant" or the agents never answer | An XMPP account is missing or its password is wrong. Register the accounts (see [What must be running](#what-must-be-running)) and check `SPADE_PASSWORD` in `.env`. |
| "OPENAI_API_KEY is not set" | Add it to `.env` ([docs/configuration.md](../../../docs/configuration.md)). |
| The Home Assistant pane is blank or asks to log in every time | Log in inside the pane; if it stays blank, reload the page once (an old Home Assistant service worker is replaced on the first load). |
| A request ends "Planning timed out" | The planner took longer than `UA_GOAL_REQUEST_TIMEOUT` (default 60 s). Raise it in `.env`, for example to 180, and restart the agents. |
| Plans run, but time conditions never fire | The plans read HASP's simulated clock. Check `curl -s http://localhost:8080/_clock` and that `sensor.sim_time` is ticking. |

More benchmark-specific problems are in [troubleshooting.md](troubleshooting.md).
