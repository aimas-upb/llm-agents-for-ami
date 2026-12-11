"""
The three AmI HMAS agents, plus the web user, started in-process for one
environment profile.

The boot follows the BEIA harness (tests/BEIA/harness.py, AgentStack.start):

    1. apply the profile's environment variables (CURRENT_ENVIRONMENT, clock);
    2. merge agents.yaml + environment.yaml; point the agents at the profile's
       platform root; ask EnvExplorer to tell the solver when discovery ends;
    3. start InteractionSolver -> EnvExplorer -> UserAssistant (the solver
       first, so it is listening when EnvExplorer reports discovery);
    4. wait for discovery, warm up the UA's execution engine;
    5. start the web user, and make it the UA's `target_jids["user"]`, so
       "Done: ..." notices reach the chat.

The services (XMPP, Home Assistant, HASP, a simulator) must already be
running: the stack checks that the platform root answers and stops there if
it does not.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Optional

import aiohttp

from ami_agents.agents.env_explorer.env_explorer_agent import EnvExplorerAgent
from ami_agents.agents.interaction_solver.interaction_solver_agent import (
    InteractionSolverAgent,
)
from ami_agents.agents.user_assistant.user_assistant_agent import UserAssistantAgent
from ami_agents.environment.connection.hmas_client import IHMASClient
from ami_agents.shared.utils import spade_compat  # noqa: F401 - patches slixmpp on import
from ami_agents.shared.utils.config_loader import ConfigLoader
from ami_agents.shared.utils.llm_tasks import log_task_llms, override_task_llms

from .profiles import Profile, apply_env, restore_env
from .web_user_agent import ReplyHandler, WebUserAgent

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "ami_agents" / "config"
SIGNIFIER_STORAGE = PROJECT_ROOT / "ami_agents" / "shared" / "memory" / "storage"

log = logging.getLogger("demo_viewer.agents")

# progress(message) — a short line for the page's status, for example
# "Waiting for environment discovery...".
Progress = Callable[[str], Awaitable[None]]
# listener(request_id, kind, data) — RequestRegistry events.
RequestListener = Callable[[str, str, Dict[str, Any]], None]
# on_alert(plan_id, conversation_id, text) — an alert a running plan raised.
AlertListener = Callable[[str, Optional[str], str], None]


# -- helpers ------------------------------------------------------------------------


class DummyHMASClient(IHMASClient):
    """EnvExplorer's HMAS client when discovery goes through the platform's
    own routes: every call answers "nothing" and changes nothing (as in the
    BEIA and lab308e harnesses)."""

    async def connect(self, endpoint_url: str) -> bool: return True
    async def disconnect(self) -> None: return None
    async def get_workspace(self, workspace_id: str): return None
    async def list_workspaces(self, parent_id: Optional[str] = None): return []
    async def get_artifact(self, artifact_id: str): return None
    async def list_artifacts(self, workspace_id: str): return []
    async def get_thing_description(self, artifact_id: str): return None
    async def invoke_action(self, artifact_id: str, action_name: str, params: dict): return {}
    async def read_property(self, artifact_id: str, property_name: str): return None
    async def write_property(self, artifact_id: str, property_name: str, value): return False
    async def subscribe_to_event(self, artifact_id: str, event_name: str, callback) -> str: return ""
    async def unsubscribe_from_event(self, subscription_id: str) -> bool: return True
    async def subscribe_to_workspace_changes(self, workspace_id: str, callback) -> str: return ""
    async def crawl_environment(self, root_workspace_id: str, depth: int = -1) -> dict: return {}


def agent_config(config: Dict[str, Any], section: str) -> Dict[str, Any]:
    """One agent's config, as main.py builds it: its own agents.yaml section
    on top of the shared keys."""
    return {**config, **(config.get(section) or {})}


def clear_signifier_storage() -> Path:
    """Empty the agents' signifier memory, so requests are planned, not
    recalled. Returns the storage directory."""
    SIGNIFIER_STORAGE.mkdir(parents=True, exist_ok=True)
    for sub in ("rdf", "json", "indexes"):
        path = SIGNIFIER_STORAGE / sub
        if path.exists():
            shutil.rmtree(path)
        path.mkdir(parents=True, exist_ok=True)
    return SIGNIFIER_STORAGE


async def platform_reachable(url: str, timeout_s: float = 5.0) -> bool:
    """True when the platform root answers below HTTP 400."""
    try:
        async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=timeout_s)) as session:
            async with session.get(url) as resp:
                return resp.status < 400
    except Exception:  # noqa: BLE001 - unreachable is the answer
        return False


# -- the stack ---------------------------------------------------------------------


class AgentStack:
    """The agents for one profile: started once, stopped once."""

    def __init__(self, profile: Profile, *, on_reply: ReplyHandler,
                 on_request_event: RequestListener, progress: Progress,
                 on_alert: Optional[AlertListener] = None) -> None:
        self.profile = profile
        self.on_reply = on_reply
        self.on_request_event = on_request_event
        self.progress = progress
        self.on_alert = on_alert

        # XMPP accounts: the agents' as in the harnesses; the web user's is
        # the profile's `user_jid` (an existing account), DEMO_VIEWER_JID only
        # when the profile names none.
        self.xmpp_server = os.getenv("SPADE_SERVER", "localhost")
        self.password = os.getenv("SPADE_PASSWORD", "password")
        self.explorer_jid = f"env_explorer@{self.xmpp_server}"
        self.assistant_jid = f"user_assistant@{self.xmpp_server}"
        self.solver_jid = f"interaction_solver@{self.xmpp_server}"
        self.user_jid = profile.user_jid or os.getenv(
            "DEMO_VIEWER_JID", f"web_interface@{self.xmpp_server}")

        self.explorer: Optional[EnvExplorerAgent] = None
        self.assistant: Optional[UserAssistantAgent] = None
        self.solver: Optional[InteractionSolverAgent] = None
        self.user: Optional[WebUserAgent] = None
        self._previous_env: Dict[str, Optional[str]] = {}

    # -- configuration ---------------------------------------------------------

    def load_config(self) -> Dict[str, Any]:
        """agents.yaml and environment.yaml merged, plus what this run decides:
        the platform root, the discovery notice, the API key, model overrides."""
        # 1. The files, with their env-var substitutions (the profile's
        #    variables are already applied, so CURRENT_ENVIRONMENT picks the entry).
        config = ConfigLoader.merge_configs(
            ConfigLoader.load_with_env_vars(str(CONFIG_DIR / "agents.yaml")),
            ConfigLoader.load_environment_config(str(CONFIG_DIR / "environment.yaml")))

        # 2. Where the agents find the environment, and who hears that
        #    discovery is done.
        root = self.profile.platform_root
        config["yggdrasil_url"] = root
        config["yggdrasil"] = {"url": root}
        config["discovery"] = {"notify_on_discovery_complete": True,
                               "notify_agents": [self.solver_jid]}

        # 3. The API key, and every task's model unless OPENAI_MODEL overrides it.
        (config.setdefault("default_llm", {}).setdefault("providers", {})
         .setdefault("openai", {}))["api_key"] = os.getenv("OPENAI_API_KEY")
        override_task_llms(config, os.getenv("OPENAI_MODEL", "").strip(),
                           os.getenv("OPENAI_REASONING_EFFORT", "").strip())
        return config

    def agent_password(self, env_var: str) -> str:
        """An agent's XMPP password: its own (`env_var`), else SPADE_PASSWORD."""
        return os.getenv(env_var) or self.password

    def set_confirmation_timeout(self, seconds: float) -> None:
        """How long a proposed plan waits for yes / no. Read by the UA at each
        proposal, so switching between live chat and sequence needs no restart."""
        if self.assistant is not None:
            self.assistant.confirmation_timeout = float(seconds)

    # -- start and stop ---------------------------------------------------------

    async def start(self, *, confirmation_timeout: float,
                    clear_signifiers: bool = False) -> None:
        """Start everything (see the module docstring). Raises RuntimeError
        when a precondition fails; the caller then calls `stop`."""
        # 1. Preconditions: the API key, and the environment answering.
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is not set (see docs/configuration.md)")
        self._previous_env = apply_env(self.profile)
        await self.progress(f"Checking the platform root {self.profile.platform_root} ...")
        if not await platform_reachable(self.profile.platform_root):
            raise RuntimeError(
                f"The platform root {self.profile.platform_root} does not answer. "
                f"Start the environment's services first: "
                f"{'; '.join(self.profile.prerequisites) or 'see the profile'}")
        if clear_signifiers:
            await self.progress(f"Cleared signifier memory at {clear_signifier_storage()}")

        # 2. The configuration, and the agents built from it.
        config = self.load_config()
        log_task_llms(config, log)
        self.explorer = EnvExplorerAgent(
            self.explorer_jid, self.agent_password("SPADE_ENV_EXPLORER_PASSWORD"),
            agent_config(config, "env_explorer"), hmas_client=DummyHMASClient())
        self.assistant = UserAssistantAgent(
            self.assistant_jid, self.agent_password("SPADE_USER_ASSISTANT_PASSWORD"),
            config=agent_config(config, "user_assistant"),
            target_jids={"explorer": self.explorer_jid, "solver": self.solver_jid,
                         "user": self.user_jid})
        self.solver = InteractionSolverAgent(
            self.solver_jid, self.agent_password("SPADE_INTERACTION_SOLVER_PASSWORD"),
            config=agent_config(config, "interaction_solver"),
            target_jids={"explorer": self.explorer_jid})
        self.set_confirmation_timeout(confirmation_timeout)
        self.assistant.requests.listeners.append(self.on_request_event)
        # A plan's alerts reach the viewer too, not only the terminal.
        if self.on_alert is not None:
            self.assistant.alert_handlers.append(self._deliver_alert)

        # 3. Start order: the solver must hear EnvExplorer's discovery notice.
        for name, agent in (("InteractionSolver", self.solver),
                            ("EnvExplorer", self.explorer),
                            ("UserAssistant", self.assistant)):
            await self.progress(f"Starting {name} ...")
            await agent.start(auto_register=True)

        # 4. Discovery of the environment, then the execution engine warmed up.
        await self.progress("Waiting for environment discovery ...")
        deadline = asyncio.get_running_loop().time() + self.profile.discovery_timeout
        while not getattr(self.explorer, "discovery_complete", False):
            if asyncio.get_running_loop().time() > deadline:
                raise RuntimeError(
                    f"Environment discovery did not complete in "
                    f"{self.profile.discovery_timeout:.0f}s")
            await asyncio.sleep(0.5)
        artifacts = len(getattr(self.explorer, "artifacts", {}) or {})
        await self.progress(f"Discovery complete: {artifacts} artifacts")
        await self.progress("Warming up the execution engine ...")
        await self.assistant.ensure_execution_engine_ready()

        # 5. The web user, last: nothing can be asked before the rest is ready.
        self.user = WebUserAgent(
            self.user_jid, os.getenv("DEMO_VIEWER_PASSWORD") or self.password,
            assistant_jid=self.assistant_jid, on_reply=self.on_reply)
        await self.user.start(auto_register=True)

    def _deliver_alert(self, behaviour: Any, alert: Any) -> None:
        """The UA's alert handler (`AlertBehaviour.act`): hands the viewer the
        plan, its conversation and what the alert says."""
        self.on_alert(behaviour.plan_id, behaviour.conversation_id, alert.text)

    async def stop(self) -> None:
        """Stop every agent that started (best effort), and put the
        environment variables back."""
        for agent in (self.user, self.assistant, self.solver, self.explorer):
            if agent is None:
                continue
            try:
                await agent.stop()
            except Exception:  # noqa: BLE001 - stopping is best effort
                log.warning("Stopping %s failed", agent.jid, exc_info=True)
        self.user = self.assistant = self.solver = self.explorer = None
        restore_env(self._previous_env)
        self._previous_env = {}

    def forget_conversations(self) -> None:
        """Drop the UA's memory of earlier threads, so a sequence request is
        not read in the light of the previous one."""
        if self.assistant is None:
            return
        conversations = getattr(self.assistant, "_conversations", None)
        if isinstance(conversations, dict):
            conversations.clear()
        clear = getattr(getattr(self.assistant, "state_memory", None), "clear", None)
        if callable(clear):
            clear()
