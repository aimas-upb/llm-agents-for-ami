"""The BEIA suite's harness: HASP, the three AmI HMAS agents and a headless user.

`run_cases.py` builds each case on top of this. What it provides, in the order a
run uses it:

    configure_logging, install_llm_counter   one log format; every LLM call counted
    discover_cases                           the case files to run
    AgentStack.start                         HASP up (started by the harness with
                                             --manage-hasp, on its `beia` profile,
                                             else expected on port 8080), then the EnvExplorer, the
                                             InteractionSolver and the UserAssistant,
                                             each with its own agents.yaml section;
                                             discovery; the headless user
    AgentStack.user.ask / wait_for_reply     a request in, the assistant's reply out
    AgentStack.capture_plan                  the plan the UserAssistant holds
    AgentStack.request_step                  one HTTP step of a case (a HASP action)
    AgentStack.stop                          everything down again

The BEIA home is the default: the five BEIA areas, `beia.yaml`, and the
simulator's clock entity (`sensor.sim_time`). Each can be overridden by setting
the variable before the run. Settings come from `ami_agents/config/agents.yaml`
and `environment.yaml`, and `.env` at the repo root, like `main.py`;
`OPENAI_MODEL` / `OPENAI_REASONING_EFFORT` override every task's model only
when set.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import shutil
import sys
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import aiohttp

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[1]
HA_DIR = PROJECT_ROOT / "ami_agents" / "environment" / "integration" / "HomeAssistant"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# -- the BEIA home -------------------------------------------------------------------

# HASP's profile for this home (beia.yaml beside hasp.py): its areas, clock and
# semantics. A profile always overrides the environment, so nothing a terminal
# exports can serve another home.
HASP_PROFILE = "beia"
# The headless user's XMPP account; it must exist on the server (Prosody may
# refuse in-band registration of a new one).
os.environ.setdefault("E2E_RUNNER_JID", f"orchestrator@{os.getenv('SPADE_SERVER', 'localhost')}")

from dotenv import load_dotenv  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")

from spade.agent import Agent  # noqa: E402
from spade.behaviour import CyclicBehaviour  # noqa: E402
from spade.message import Message as SpadeMessage  # noqa: E402
from spade.template import Template  # noqa: E402

from ami_agents.agents.env_explorer.env_explorer_agent import EnvExplorerAgent  # noqa: E402
from ami_agents.agents.interaction_solver.interaction_solver_agent import (  # noqa: E402
    InteractionSolverAgent,
)
from ami_agents.agents.user_assistant.user_assistant_agent import UserAssistantAgent  # noqa: E402
from ami_agents.environment.connection.hmas_client import IHMASClient  # noqa: E402
from ami_agents.shared.utils import spade_compat  # noqa: E402,F401
from ami_agents.shared.utils.config_loader import ConfigLoader  # noqa: E402
from ami_agents.shared.utils.config_resolver import resolve_yggdrasil_url  # noqa: E402
from ami_agents.shared.utils.demo_log import demo  # noqa: E402
from ami_agents.shared.utils.llm_tasks import log_task_llms, override_task_llms  # noqa: E402

CONFIG_DIR = PROJECT_ROOT / "ami_agents" / "config"


# -- small helpers ------------------------------------------------------------------------

def require_env(var: str) -> str:
    """The variable's value; RuntimeError when it is unset or empty."""
    value = os.getenv(var, "").strip()
    if not value:
        raise RuntimeError(f"Missing required environment variable: {var}")
    return value


def configure_logging(level: str) -> logging.Logger:
    """One log format for the run, the chattiest libraries quieted; the runner's logger."""
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO),
                        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    for noisy in ("spade", "slixmpp", "httpx", "aiohttp.access",
                  "ami_agents.shared.ontologies.loader"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return logging.getLogger("BEIARunner")


def discover_cases(args: argparse.Namespace) -> List[Path]:
    """The case files to run: `--case`, else every case in `--case-dir`,
    narrowed to `--case-name` when given (ValueError when none matches)."""
    # 1. One file named on the command line.
    if args.case:
        return [Path(args.case).resolve()]
    # 2. The folder's cases, optionally one by its `name`.
    cases = sorted(p for p in Path(args.case_dir).resolve().glob("*.json") if p.is_file())
    if not args.case_name:
        return cases
    matches = [p for p in cases if json.loads(p.read_text()).get("name") == args.case_name]
    if not matches:
        raise ValueError(f"No case named {args.case_name!r} in {args.case_dir}")
    return matches


def clear_signifier_storage() -> Path:
    """Empty the agents' signifier memory, so a case is planned, not recalled."""
    storage_dir = PROJECT_ROOT / "ami_agents" / "shared" / "memory" / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    for sub in ("rdf", "json", "indexes"):
        path = storage_dir / sub
        if path.exists():
            shutil.rmtree(path)
        path.mkdir(parents=True, exist_ok=True)
    return storage_dir


def agent_config(config: Dict[str, Any], section: str) -> Dict[str, Any]:
    """One agent's config, as main.py builds it: its own agents.yaml section
    (jid, llm, planning, ...) on top of the shared keys."""
    return {**config, **(config.get(section) or {})}


@dataclass
class CaseResult:
    """One case's outcome: whether it passed, and everything recorded on the way."""
    path: Path
    passed: bool
    details: Dict[str, Any]


# -- counting LLM calls ---------------------------------------------------------------------

class LLMCallCounter:
    """Calls and tokens of the running case, in total and per phase
    ("initial_prompt" while the request is planned, "confirmation" after)."""

    PHASES = ("initial_prompt", "confirmation", "other")
    total_calls = 0
    input_tokens = 0
    output_tokens = 0
    current_phase = "other"
    phase_usage: Dict[str, Dict[str, int]] = {}

    @classmethod
    def reset(cls) -> None:
        """Zero every count, for a new case."""
        cls.total_calls = cls.input_tokens = cls.output_tokens = 0
        cls.current_phase = "other"
        cls.phase_usage = {p: {"llm_calls": 0, "input_tokens": 0, "output_tokens": 0}
                           for p in cls.PHASES}

    @classmethod
    def increment(cls, input_tokens: int = 0, output_tokens: int = 0) -> None:
        """Count one call in the current phase."""
        usage = cls.phase_usage.setdefault(
            cls.current_phase, {"llm_calls": 0, "input_tokens": 0, "output_tokens": 0})
        usage["llm_calls"] += 1
        usage["input_tokens"] += int(input_tokens or 0)
        usage["output_tokens"] += int(output_tokens or 0)
        cls.total_calls += 1
        cls.input_tokens += int(input_tokens or 0)
        cls.output_tokens += int(output_tokens or 0)

    @classmethod
    def snapshot(cls) -> Dict[str, int]:
        """The totals and the per-phase counts, as flat result fields."""
        out = {"llm_calls": cls.total_calls, "input_tokens": cls.input_tokens,
               "output_tokens": cls.output_tokens}
        for phase in cls.PHASES:
            for metric, value in (cls.phase_usage.get(phase) or {}).items():
                out[f"{phase}_{metric}"] = value
        return out

    @classmethod
    @contextmanager
    def phase(cls, phase: str):
        """`with`: count the calls made inside it in `phase`."""
        previous, cls.current_phase = cls.current_phase, phase if phase in cls.PHASES else "other"
        try:
            yield
        finally:
            cls.current_phase = previous


def install_llm_counter() -> None:
    """Count every LLM call of the run, whichever API it goes over: Chat
    Completions and the Responses API name their token counts differently."""
    # 1. The two `create` methods; neither is wrapped twice.
    try:
        from openai.resources.chat.completions.completions import AsyncCompletions
        from openai.resources.responses import AsyncResponses
    except Exception:  # noqa: BLE001 - no openai, nothing to count
        return
    for api, tokens_in, tokens_out in ((AsyncCompletions, "prompt_tokens", "completion_tokens"),
                                       (AsyncResponses, "input_tokens", "output_tokens")):
        if getattr(api.create, "_beia_counting", False):
            continue

        # 2. The wrapper: call, then count with the API's own token names.
        def wrap(original, tokens_in=tokens_in, tokens_out=tokens_out):
            async def counted(self, *args, **kwargs):
                response = await original(self, *args, **kwargs)
                usage = getattr(response, "usage", None)
                LLMCallCounter.increment(getattr(usage, tokens_in, 0) if usage else 0,
                                         getattr(usage, tokens_out, 0) if usage else 0)
                return response
            counted._beia_counting = True  # type: ignore[attr-defined]
            return counted

        api.create = wrap(api.create)


# -- the services and agents ------------------------------------------------------------------

class ManagedService:
    """A child process the run starts and stops (HASP, with --manage-hasp);
    its output goes to the run's log, prefixed with its name."""

    def __init__(self, *, name: str, argv: List[str], cwd: Path, logger: logging.Logger,
                 env: Optional[Dict[str, str]] = None) -> None:
        """The command line, its working folder and environment."""
        self.name, self.argv, self.cwd, self.logger, self.env = name, argv, cwd, logger, env
        self.process: Optional[asyncio.subprocess.Process] = None
        self._log_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """Start the process, unless it is running; stream its output to the log."""
        if self.process is not None and self.process.returncode is None:
            return
        self.logger.info("Starting managed %s: %s", self.name, " ".join(self.argv))
        self.process = await asyncio.create_subprocess_exec(
            *self.argv, cwd=str(self.cwd), env=self.env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        self._log_task = asyncio.create_task(self._drain())

    async def stop(self) -> None:
        """Terminate the process (kill it after 8 s), and stop streaming its output."""
        # 1. The process.
        process, self.process = self.process, None
        if process is not None and process.returncode is None:
            self.logger.info("Stopping managed %s", self.name)
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=8.0)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
        # 2. The output reader.
        if self._log_task is not None:
            try:
                await asyncio.wait_for(self._log_task, timeout=2.0)
            except asyncio.TimeoutError:
                self._log_task.cancel()
            self._log_task = None

    async def _drain(self) -> None:
        """Copy the process's output into the log, line by line."""
        process = self.process
        if process is None or process.stdout is None:
            return
        while line := await process.stdout.readline():
            self.logger.info("[%s] %s", self.name, line.decode(errors="replace").rstrip())


class DummyHMASClient(IHMASClient):
    """The EnvExplorer's HMAS client when discovery goes through HASP's own
    routes: every call answers "nothing" and changes nothing."""

    async def connect(self, endpoint_url: str) -> bool:
        return True

    async def disconnect(self) -> None:
        return None

    async def get_workspace(self, workspace_id: str):
        return None

    async def list_workspaces(self, parent_id: Optional[str] = None):
        return []

    async def get_artifact(self, artifact_id: str):
        return None

    async def list_artifacts(self, workspace_id: str):
        return []

    async def get_thing_description(self, artifact_id: str):
        return None

    async def invoke_action(self, artifact_id: str, action_name: str, params: dict):
        return {}

    async def read_property(self, artifact_id: str, property_name: str):
        return None

    async def write_property(self, artifact_id: str, property_name: str, value):
        return False

    async def subscribe_to_event(self, artifact_id: str, event_name: str, callback) -> str:
        return ""

    async def unsubscribe_from_event(self, subscription_id: str) -> bool:
        return True

    async def subscribe_to_workspace_changes(self, workspace_id: str, callback) -> str:
        return ""

    async def crawl_environment(self, root_workspace_id: str, depth: int = -1) -> dict:
        return {}


class HeadlessUserAgent(Agent):
    """The user, scripted: sends a request to the UserAssistant on one thread
    and queues the assistant's replies on that thread."""

    def __init__(self, jid: str, password: str, *, assistant_jid: str) -> None:
        """A user talking to `assistant_jid`, on a fresh conversation thread."""
        super().__init__(jid, password)
        self.assistant_jid = assistant_jid
        self.thread_id = str(uuid.uuid4())
        self.reply_queue: asyncio.Queue = asyncio.Queue()

    async def setup(self) -> None:
        """Listen for the assistant's chat replies."""
        template = Template()
        template.set_metadata("message_type", "llm")
        self.add_behaviour(self.ReceiveReply(), template=template)

    def reset_thread(self) -> str:
        """Start a new conversation thread; replies of the old one are dropped."""
        self.thread_id = str(uuid.uuid4())
        self.drain_replies()
        return self.thread_id

    async def ask(self, text: str) -> None:
        """Send `text` to the assistant, as the user."""
        behaviour = self.Send(text)
        self.add_behaviour(behaviour)
        await behaviour.join()

    async def wait_for_reply(self, timeout_s: float) -> str:
        """The assistant's next reply on this thread; TimeoutError after `timeout_s`."""
        return await asyncio.wait_for(self.reply_queue.get(), timeout=timeout_s)

    def drain_replies(self) -> None:
        """Drop the replies not read yet."""
        while not self.reply_queue.empty():
            self.reply_queue.get_nowait()

    class ReceiveReply(CyclicBehaviour):
        """Queue each chat reply that belongs to the current thread."""

        async def run(self) -> None:
            msg = await self.receive(timeout=1)
            if msg and str(getattr(msg, "thread", "") or "") == self.agent.thread_id:
                await self.agent.reply_queue.put(msg.body or "")

    class Send(CyclicBehaviour):
        """Send one chat message on the current thread, then end."""

        def __init__(self, text: str) -> None:
            super().__init__()
            self.text = text

        async def run(self) -> None:
            msg = SpadeMessage(to=self.agent.assistant_jid)
            msg.set_metadata("message_type", "llm")
            msg.thread = self.agent.thread_id
            msg.body = self.text
            await self.send(msg)
            self.kill()


class AgentStack:
    """HASP, the three agents and the headless user, for a whole run.

    `args` are the runner's options: `manage_hasp`, `hasp_host`,
    `service_start_timeout`, `discovery_timeout`, `skip_prewarm`,
    `clear_signifiers`, `response_timeout`.
    """

    def __init__(self, args: argparse.Namespace, logger: logging.Logger) -> None:
        """Where everything is: XMPP accounts, HASP's URL, Home Assistant's URL."""
        # 1. The options and the XMPP accounts.
        self.args, self.logger = args, logger
        self.xmpp_server = os.getenv("SPADE_SERVER", "localhost")
        self.password = os.getenv("SPADE_PASSWORD", "password")
        self.explorer_jid = f"env_explorer@{self.xmpp_server}"
        self.assistant_jid = f"user_assistant@{self.xmpp_server}"
        self.solver_jid = f"interaction_solver@{self.xmpp_server}"
        self.runner_jid = os.environ["E2E_RUNNER_JID"]
        # 2. HASP (the agents' HMAS endpoint) and Home Assistant.
        self.hasp_url = resolve_yggdrasil_url(ConfigLoader.load_environment_config(
            str(CONFIG_DIR / "environment.yaml"))).rstrip("/")
        self.ha_base_url = (os.getenv("HA_BASE_URL") or os.getenv(
            "HA_URL", "ws://localhost:8123/api/websocket").replace("ws://", "http://")
            .replace("wss://", "https://").split("/api/websocket")[0]).rstrip("/")
        self.response_timeout = float(args.response_timeout)
        # Models come from agents.yaml; OPENAI_MODEL, when set, overrides every task.
        self.model_name = os.getenv("OPENAI_MODEL", "").strip() or "agents.yaml"
        # 3. What start() creates.
        self.explorer: Optional[EnvExplorerAgent] = None
        self.assistant: Optional[UserAssistantAgent] = None
        self.solver: Optional[InteractionSolverAgent] = None
        self.user: Optional[HeadlessUserAgent] = None
        self.hasp_service: Optional[ManagedService] = None

    # -- configuration -----------------------------------------------------------------------

    def load_config(self) -> Dict[str, Any]:
        """agents.yaml and environment.yaml merged, plus what the run decides:
        HASP's URL, the discovery notice, the API key, the model overrides."""
        # 1. The files, with their env-var substitutions.
        config = ConfigLoader.merge_configs(
            ConfigLoader.load_with_env_vars(str(CONFIG_DIR / "agents.yaml")),
            ConfigLoader.load_environment_config(str(CONFIG_DIR / "environment.yaml")))
        # 2. Where the agents find the home, and who hears that discovery is done.
        config["yggdrasil_url"] = self.hasp_url
        config["yggdrasil"] = {"url": self.hasp_url}
        config["discovery"] = {"notify_on_discovery_complete": True,
                               "notify_agents": [self.solver_jid]}
        # 3. The API key; every task's model and effort, agents.yaml's unless overridden.
        (config.setdefault("default_llm", {}).setdefault("providers", {})
         .setdefault("openai", {}))["api_key"] = os.getenv("OPENAI_API_KEY")
        override_task_llms(config, os.getenv("OPENAI_MODEL", "").strip(),
                           os.getenv("OPENAI_REASONING_EFFORT", "").strip())
        return config

    def agent_password(self, env_var: str) -> str:
        """An agent's XMPP password: its own (`env_var`), else SPADE_PASSWORD."""
        return os.getenv(env_var) or self.password

    # -- HASP -------------------------------------------------------------------------------------

    def _hasp_service(self) -> ManagedService:
        """HASP as a child process on the BEIA profile, on the port of the
        agents' HMAS URL. HASP configures itself from HASP_PROFILE at startup;
        its token comes from the repository's .env."""
        port = urlparse(self.hasp_url).port or 80
        env = os.environ.copy()
        env["PYTHONPATH"] = os.pathsep.join(
            p for p in (str(PROJECT_ROOT), str(HA_DIR), env.get("PYTHONPATH", "")) if p)
        env["HASP_PROFILE"] = HASP_PROFILE
        return ManagedService(
            name="hasp", cwd=HA_DIR, logger=self.logger, env=env,
            argv=[sys.executable, "-m", "uvicorn", "hasp:app",
                  "--host", self.args.hasp_host, "--port", str(port)])

    async def wait_for_hasp(self, timeout_s: float) -> None:
        """Until HASP answers for the garage; RuntimeError after `timeout_s`."""
        url = f"{self.hasp_url}/workspaces/garaj/artifacts"
        deadline = asyncio.get_running_loop().time() + timeout_s
        last_error = ""
        while asyncio.get_running_loop().time() < deadline:
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as s:
                    async with s.get(url) as resp:
                        if resp.status < 400:
                            return
                        last_error = f"HTTP {resp.status}"
            except Exception as exc:  # noqa: BLE001 - not up yet
                last_error = str(exc)
            await asyncio.sleep(0.5)
        raise RuntimeError(
            f"HASP is not reachable at {url}: {last_error}. Start it, or pass --manage-hasp.")

    # -- start and stop ---------------------------------------------------------------------------

    async def start(self) -> None:
        """HASP, the three agents, discovery, then the headless user."""
        # 1. Preconditions, memory, models.
        require_env("OPENAI_API_KEY")
        if self.args.clear_signifiers:
            self.logger.info("Cleared signifier storage at %s", clear_signifier_storage())
        config = self.load_config()
        log_task_llms(config, self.logger)

        # 2. HASP: started here with --manage-hasp, else it must already be up.
        if self.args.manage_hasp:
            self.hasp_service = self._hasp_service()
            await self.hasp_service.start()
        await self.wait_for_hasp(float(self.args.service_start_timeout))

        # 3. The agents, each with its own agents.yaml section and XMPP password.
        self.explorer = EnvExplorerAgent(
            self.explorer_jid, self.agent_password("SPADE_ENV_EXPLORER_PASSWORD"),
            agent_config(config, "env_explorer"), hmas_client=DummyHMASClient())
        self.assistant = UserAssistantAgent(
            self.assistant_jid, self.agent_password("SPADE_USER_ASSISTANT_PASSWORD"),
            config=agent_config(config, "user_assistant"),
            target_jids={"explorer": self.explorer_jid, "solver": self.solver_jid})
        self.solver = InteractionSolverAgent(
            self.solver_jid, self.agent_password("SPADE_INTERACTION_SOLVER_PASSWORD"),
            config=agent_config(config, "interaction_solver"),
            target_jids={"explorer": self.explorer_jid})
        for agent in (self.solver, self.explorer, self.assistant):
            await agent.start(auto_register=True)

        # 4. Discovery of the home, then the execution engine warmed up.
        timeout = float(self.args.discovery_timeout)
        self.logger.info(demo("Waiting for EnvExplorer discovery for up to %.0fs"), timeout)
        deadline = asyncio.get_running_loop().time() + timeout
        while not getattr(self.explorer, "discovery_complete", False):
            if asyncio.get_running_loop().time() > deadline:
                raise RuntimeError(f"EnvExplorer discovery did not complete in {timeout:.0f}s")
            await asyncio.sleep(0.5)
        if not self.args.skip_prewarm:
            await self.assistant.ensure_execution_engine_ready()

        # 5. The user.
        self.user = HeadlessUserAgent(self.runner_jid, self.password,
                                      assistant_jid=self.assistant_jid)
        await self.user.start(auto_register=True)

    async def stop(self) -> None:
        """The user and the agents, then HASP if this run started it."""
        for agent in (self.user, self.assistant, self.solver, self.explorer):
            if agent is not None:
                try:
                    await agent.stop()
                except Exception:  # noqa: BLE001 - stopping is best effort
                    pass
        if self.hasp_service is not None:
            await self.hasp_service.stop()
        await asyncio.sleep(1)

    # -- per case ---------------------------------------------------------------------------------

    def new_conversation(self) -> None:
        """A fresh thread, and the UserAssistant's memory of earlier ones forgotten."""
        if not self.assistant or not self.user:
            return
        self.user.reset_thread()
        conversations = getattr(self.assistant, "_conversations", None)
        if isinstance(conversations, dict):
            conversations.clear()
        clear = getattr(getattr(self.assistant, "state_memory", None), "clear", None)
        if callable(clear):
            clear()

    def capture_plan(self, details: Dict[str, Any]) -> None:
        """Record the plan the UserAssistant holds for this conversation, if any."""
        try:
            conv = self.assistant.get_conversation(self.user.thread_id)
        except Exception:  # noqa: BLE001 - no conversation yet
            return
        for key in ("plan_json", "plan_summary", "plan_hash"):
            value = getattr(conv, key, None)
            if value:
                details["plan" if key == "plan_json" else key] = value

    def resolve_url(self, path: str) -> str:
        """A case's path as a full URL: a HASP path, or a URL given whole."""
        return path if path.startswith(("http://", "https://")) else \
            f"{self.hasp_url}/{path.lstrip('/')}"

    async def request_step(self, step: Dict[str, Any]) -> None:
        """One HTTP step of a case (a HASP action, by default a POST);
        AssertionError when the status is not the expected one."""
        method = str(step.get("method", "POST")).upper()
        url = self.resolve_url(str(step.get("path") or step.get("url")))
        expected = int(step.get("expect_status", 200))
        async with aiohttp.ClientSession() as session:
            async with session.request(method, url, json=step.get("json")) as resp:
                if resp.status != expected:
                    raise AssertionError(f"{method} {url}: expected HTTP {expected}, "
                                         f"got {resp.status}: {await resp.text()}")
