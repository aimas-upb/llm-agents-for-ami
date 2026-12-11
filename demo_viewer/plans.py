"""
demo_viewer/plans.py — the data of the Plans view (/demo/plans).

The view lists every plan the UserAssistant has seen since the agents were
started, in two groups:

    achievement   running (created, running, paused)
                  finalized (completed, failed, cancelled)
                  rejected (proposed, refused by the user)
    maintenance   plans that keep watching: type maintenance, or a dependency
                  plan whose tree repeats without end (`long_running`)

Two sources feed it, because a rejected plan never reaches the UA's plan
registry:
- the UA's `PlanRegistry` records: every plan handed to execution, with its
  status, tree, registration time and when it last acted;
- a `PlanBook` fed by the UA's request events: what each request asked, the
  plan(s) proposed for it with their summary, and how the request ended.

Example: "cool the garage if there is solar" is proposed and approved, so the
book holds the proposal (summary, tree) and the registry holds plan-1 running
under dependency, long_running. The view lists plan-1 under maintenance with
the book's summary and the record's `last_acted_at` as last triggered. Had the
user refused, the registry would hold nothing, and the book's proposal would
be listed under maintenance, marked rejected.

Pure: no SPADE, no I/O; the session calls `plans_view` on each page poll.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

# Statuses a registered achievement plan is listed under.
RUNNING = ("created", "running", "paused")
FINALIZED = ("completed", "failed", "cancelled")

# Execution modes of a proposed plan entry that keep it watching.
MAINTENANCE_MODES = ("maintenance", "persistent")


# -- the request side: proposals ------------------------------------------------

@dataclass
class Proposal:
    """One request's proposed plan(s), and how the request ended."""

    request_id: str
    user_text: str = ""
    plan: Optional[Dict[str, Any]] = None
    summary: str = ""
    proposed_at: Optional[datetime] = None
    outcome: Optional[str] = None


@dataclass
class PlanBook:
    """The proposals seen this run, keyed by request id.

    Fed with every UA request event; keeps only what the Plans view needs
    and the plan registry does not have.
    """

    proposals: Dict[str, Proposal] = field(default_factory=dict)

    def on_request_event(self, request_id: str, kind: str,
                         data: Dict[str, Any]) -> None:
        """Record one RequestRegistry event.

        Returns nothing. Only three kinds matter: the opening (for the
        user's words), the proposal (plan and summary) and the close (the
        outcome, which tells a rejected proposal from an accepted one).
        """
        # 1. The request's own record, made on first sight.
        proposal = self.proposals.setdefault(request_id, Proposal(request_id))

        # 2. What each kind of event adds to it.
        if kind == "request_opened":
            proposal.user_text = data.get("user_text") or ""
        elif kind == "plan_proposed":
            proposal.plan = data.get("plan") or {}
            proposal.summary = data.get("summary") or ""
            proposal.proposed_at = datetime.now()
        elif kind == "request_closed":
            proposal.outcome = data.get("outcome")

    def clear(self) -> None:
        """Forget every proposal: a new agent run starts an empty view."""
        self.proposals.clear()


# -- the view ----------------------------------------------------------------------

def plans_view(book: PlanBook, records: Iterable[Any]) -> Dict[str, Any]:
    """The Plans view's data, newest first within each group.

    Returns {"achievement": {"running", "finalized", "rejected"},
    "maintenance"}, each a list of items (see `_record_item`). `records` are
    the UA's `PlanRecord`s; registered plans come from them, rejected ones
    from the book's proposals whose request closed as "rejected".
    """
    view: Dict[str, Any] = {
        "achievement": {"running": [], "finalized": [], "rejected": []},
        "maintenance": [],
    }

    # 1. Registered plans: maintenance by lifecycle, achievement by status.
    for record in records:
        item = _record_item(record, book.proposals.get(record.request_id or ""))
        if item["maintenance"]:
            view["maintenance"].append(item)
        elif item["status"] in FINALIZED:
            view["achievement"]["finalized"].append(item)
        else:
            view["achievement"]["running"].append(item)

    # 2. Rejected proposals, one item per proposed plan tree.
    for proposal in book.proposals.values():
        if proposal.outcome != "rejected" or not proposal.plan:
            continue
        for item in _rejected_items(proposal):
            group = view["maintenance"] if item["maintenance"] \
                else view["achievement"]["rejected"]
            group.append(item)

    # 3. Newest first: ISO times sort as text.
    for group in (view["maintenance"], *view["achievement"].values()):
        group.sort(key=lambda item: item["registered"] or "", reverse=True)
    return view


def _record_item(record: Any, proposal: Optional[Proposal]) -> Dict[str, Any]:
    """One registered plan as a view item.

    Returns its id, request, goal, status and registration time, plus the
    summary (from the request's proposal, when seen) and tree for the
    expansion. A maintenance item adds `last_triggered`: when it last acted,
    else when it last completed a round.
    """
    # 1. What kind of plan: a maintenance type, or a dependency plan that
    #    repeats without end.
    plan = record.plan
    plan_type = plan.plan_type.value
    maintenance = plan_type == "maintenance" or (
        plan_type == "dependency" and bool(plan.metadata.get("long_running")))

    # 2. The item.
    item = {
        "plan_id": record.plan_id,
        "request_id": record.request_id,
        "goal": plan.goal_intent or plan.goal_description,
        "user_text": plan.goal_description,
        "status": plan.status.value,
        "plan_type": plan_type,
        "maintenance": maintenance,
        "registered": _iso(plan.timestamp_created),
        "finished": _iso(record.finished_at),
        "error": record.error,
        "summary": proposal.summary if proposal else "",
        "tree": plan.behavior_tree.tree_spec if plan.behavior_tree else None,
    }

    # 3. When a watching plan last triggered.
    if maintenance:
        item["last_triggered"] = _iso(record.last_acted_at
                                      or plan.timestamp_last_executed)
    return item


def _rejected_items(proposal: Proposal) -> List[Dict[str, Any]]:
    """The view items of a rejected proposal, one per proposed tree.

    Returns items shaped like `_record_item`'s, with status "rejected", the
    proposal's time as registration time and no plan id (the plan was never
    registered).
    """
    # 1. A multi-plan envelope carries one entry per goal; a single tree is
    #    the envelope itself.
    plan = proposal.plan or {}
    entries = plan.get("plans") if isinstance(plan.get("plans"), list) else [plan]

    # 2. One item per entry that has a tree.
    items = []
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("tree"):
            continue
        intent = entry.get("intent") if isinstance(entry.get("intent"), dict) else {}
        mode = str(entry.get("execution_mode") or intent.get("execution_mode") or "")
        maintenance = bool(entry.get("long_running")) or mode in MAINTENANCE_MODES
        item = {
            "plan_id": None,
            "request_id": proposal.request_id,
            "goal": intent.get("text_intent") or proposal.user_text,
            "user_text": proposal.user_text,
            "status": "rejected",
            "plan_type": mode or None,
            "maintenance": maintenance,
            "registered": _iso(proposal.proposed_at),
            "finished": None,
            "error": None,
            "summary": proposal.summary,
            "tree": entry.get("tree"),
        }
        if maintenance:
            item["last_triggered"] = None
        items.append(item)
    return items


def _iso(moment: Optional[datetime]) -> Optional[str]:
    """A time as ISO text for the page, or None."""
    return moment.isoformat(timespec="seconds") if moment else None
