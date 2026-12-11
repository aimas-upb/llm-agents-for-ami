# Demo viewer

A web page for talking to a smart environment through the AmI HMAS agents. It works with any environment that a **profile** describes.

```bash
conda run --no-capture-output -n ami-agents python demo_viewer/server.py --profile <id>
# open http://localhost:8765/demo
```

The page has three panes:
- the environment's Home Assistant dashboard, if the profile has one;
- the chat;
- the results log.

It has two modes:
- **Live chat** (default). You type requests. The assistant's questions and plan proposals come back to the chat, and you answer them there.
- **Sequence**. The profile's requests are sent in order. Each request ends when no plan can be produced, or when its plan is proposed and accepted automatically.

The results log shows only the results of each request: segmentation (with `[GOAL I]`, `[GOAL II]`, … tags when there are several goals), goal structuring and the final plans. Everything the agents log goes to a debug log file instead, one per start, in `logs/demo_viewer/`. Two header buttons open the environment's knowledge graph from its platform root: as raw Turtle, or in a node-by-node explorer. A third, **Plans**, opens every plan of the current agent run, grouped as achievement (running, finalized, rejected) or maintenance; each unfolds to its summary and behaviour tree, and a maintenance plan shows when it last triggered.

The viewer starts only the agents. XMPP, the platform (HASP or Yggdrasil) and any simulator must already be running.

**Worked example:** the BEIA living lab, from setup to operation: [tests/BEIA/docs/demo-viewer.md](../tests/BEIA/docs/demo-viewer.md).

## Profiles

A profile is `demo_viewer/profiles/<id>.yaml`. Values may use `${VAR:-default}`, filled in from the environment when the profile is loaded. Every key the viewer reads:

| Key | Required | What it sets |
|---|---|---|
| `name` | yes | the name shown on the page |
| `environment` | yes | the `environment.yaml` entry the agents load (`CURRENT_ENVIRONMENT`) |
| `platform_root` | yes | the environment's HMAS entry point: where the agents discover it, and where the KG buttons start |
| `home_assistant.url` | no | Home Assistant, shown in the left pane; leave `home_assistant` out to show no dashboard |
| `home_assistant.dashboard_path` | no | the dashboard page (default `/home/overview`) |
| `env_vars` | no | variables set for the agents while they run, and put back when they stop, for example the clock (`CLOCK_SOURCE`, `CLOCK_URL`) |
| `live_chat.confirmation_timeout` | no | seconds a proposed plan waits for yes/no in live chat before it is assumed approved (default 600) |
| `sequence.requests` | no | the sequence's requests, listed |
| `sequence.requests_from_cases` | no | a glob of case files, relative to the repository root; each file's `query` is a request, in file-name order, after any listed ones |
| `sequence.confirmation_timeout` | no | the same window in sequence mode (default 5; plans are accepted at once anyway) |
| `sequence.request_timeout` | no | seconds one sequence request may take before the sequence moves on (default 300) |
| `discovery_timeout` | no | seconds to wait for the agents to discover the environment (default 300) |
| `prerequisites` | no | the services to start first, quoted when the platform does not answer |

Shipped profiles:
- `beia`: the BEIA living lab, with the six BEIA benchmark requests;
- `lab308e`: lab 308e, with the five `tests/e2e-lab308e` requests.

To add an environment:
1. Copy one of the shipped profiles and change its keys.
2. Start the viewer with `--profile <new id>`, or pick it in the page's drop-down while the agents are stopped.

## Accounts and settings

| Variable | Default | Meaning |
|---|---|---|
| `DEMO_VIEWER_PROFILE` | `lab308e` | the profile when `--profile` is not given |
| `DEMO_VIEWER_JID` | `web_interface@$SPADE_SERVER` | the viewer's XMPP account, used only when the profile names none in `user_jid` (both shipped profiles name `orchestrator@localhost`); it must exist (`prosodyctl register web_interface localhost <password>`) |
| `DEMO_VIEWER_PASSWORD` | `$SPADE_PASSWORD` | its password |

The agents' own settings (`OPENAI_API_KEY`, `SPADE_SERVER`, `SPADE_PASSWORD`, the per-agent passwords, `OPENAI_MODEL`) are read from `.env` as for the other runners ([docs/configuration.md](../docs/configuration.md)).

## Files

| File | What it does |
|---|---|
| `server.py` | the web server: pages, controls, the session WebSocket, the KG endpoint |
| `session.py` | the one session: agents, mode, chat, results log, browsers |
| `agent_stack.py` | starts and stops the three agents and the web user for a profile |
| `web_user_agent.py` | the XMPP user speaking for the browser |
| `conversation.py` | live chat: where a typed line goes (new request, plan answer, clarification answer) |
| `sequence.py` | the predefined sequence |
| `panel_log.py` | turns the agents' request events into results-log entries |
| `debug_log.py` | the debug log file |
| `kg.py` | fetches one graph resource for the KG explorer |
| `plans.py` | the Plans view's data: the UA's plans this run, by kind and status |
| `ha_proxy.py` | serves Home Assistant from the viewer's own address, so its dashboard can be shown in a pane |
| `profiles.py`, `profiles/` | profile loading, and the profiles |
| `static/` | the pages (`index.html`, `kg.html`, `plans.html`), their script and styles |

## How it talks to the assistant

The UserAssistant tags every message it sends the user with `ua_event`:

| `ua_event` | Meaning |
|---|---|
| `answer` | an answer |
| `clarification` | a question the user must answer |
| `plan_proposal` | a plan waiting for yes/no |
| `no_plan` | the request produced no plan |
| `plan_rejected` | the plan was rejected |
| `execution_notice` | a plan finished, stopped or failed |
| `error` | something failed |

Messages that belong to a request also carry `active_request_id`.

The viewer answers in the way the assistant expects:
- **A plan proposal:** the yes/no carries that `active_request_id` and no `message_type`, so it reaches the waiting request and does not start a new one.
- **A clarification:** the answer carries `clarifies_request=<id>`. The assistant then merges the answer with the goal it asked about.

The results log is fed by the UserAssistant's request events (`agent.requests.listeners`), not by its log lines.
