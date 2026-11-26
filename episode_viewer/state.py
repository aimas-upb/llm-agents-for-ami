"""The home as a room -> device -> attribute tree, and the initial-vs-final diff.

Two home states exist per episode: the initial one (rebuilt from the benchmark, or taken from
the trace) and the final one (``final_home_state`` of the record, or one of its
``snapshots[]``). Both have the shape ``{rooms: {<room>: {state: {}, devices: [{device_id,
device_type, attributes, constraints}]}}, current_tick, current_time}``. This module turns
that into an ordered tree for display and compares two of them.

What a change means differs by suite (record-shape scan, section 5):

* HomeBench: ``final_home_state.current_tick`` is 0 and nothing drifts, so a changed attribute
  on a device an executed action touched is the agent's (``agent``); a change anywhere else has
  no explanation and is ``unattributed`` (the scan found none).
* SimuHome: nearly every attribute drifts with simulated time (humidity, countdowns, room
  ``state``), so a change on a device no action touched is ``drift``; on a touched device it is
  ``agent`` unless the attribute is a known drifting one (``MeasuredValue``, ``CountdownTime``).

The cause is a device-level heuristic, not an attribute-level replay: it says "an action
reached this device", not "this action wrote this attribute".

Example: SimuHome ``qt2_feasible_seed_16``: ``utility_room_on_off_light_1  1.OnOff.OnOff
False -> True`` is ``agent`` (an action's url ends ``/utility_room_on_off_light_1/actions/
onOff``); ``2.RelativeHumidityMeasurement.MeasuredValue`` on a dehumidifier no action touched
is ``drift``.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

from .config import SIMUHOME
from .jsonio import as_dict, as_list

# ``.../<device_id>/actions/<affordance>`` at the end of an executed action's url.
ACTION_URL = re.compile(r"/([^/]+)/actions/[^/]+/?$")
# Attribute path endings that change with simulated time even when the agent touched the device.
DRIFT_ATTRIBUTE_SUFFIXES = (".MeasuredValue", ".CountdownTime")

CAUSE_AGENT = "agent"
CAUSE_DRIFT = "drift"
CAUSE_UNATTRIBUTED = "unattributed"


# -- the tree -----------------------------------------------------------------------

def state_tree(home: Any) -> Optional[Dict[str, Any]]:
    """The home state as an ordered tree for display, or None when ``home`` is not a state.

    ``rooms`` is a list (the stored dict, in stored order) of ``{room, state, devices}``, each
    device ``{device_id, device_type, attributes, constraints}``; ``counts`` totals rooms,
    devices and attributes so a frontend can show the size without walking the tree.
    """
    if not isinstance(home, dict) or not isinstance(home.get("rooms"), dict):
        return None
    rooms: List[Dict[str, Any]] = []
    devices_total = attributes_total = 0
    for room, body in home["rooms"].items():
        devices = [d for d in as_list(as_dict(body).get("devices")) if isinstance(d, dict)]
        for device in devices:
            attributes_total += len(as_dict(device.get("attributes")))
        devices_total += len(devices)
        rooms.append({
            "room": room,
            "state": as_dict(as_dict(body).get("state")),
            "devices": [{"device_id": d.get("device_id"), "device_type": d.get("device_type"),
                         "attributes": as_dict(d.get("attributes")),
                         "constraints": as_dict(d.get("constraints"))} for d in devices],
        })
    return {"current_tick": home.get("current_tick"), "current_time": home.get("current_time"),
            "base_time": home.get("base_time"), "rooms": rooms,
            "counts": {"rooms": len(rooms), "devices": devices_total,
                       "attributes": attributes_total}}


def snapshot_ticks(record: Any) -> List[int]:
    """The ticks at which the record holds an intermediate home state (``snapshots[]``).
    HomeBench has them only for lockstep episodes; SimuHome for the scheduled ones."""
    return [s["tick"] for s in as_list(as_dict(record).get("snapshots"))
            if isinstance(s, dict) and isinstance(s.get("tick"), int)]


def state_at(record: Any, tick: Optional[int]) -> Any:
    """The home state to compare against: the snapshot at ``tick``, or ``final_home_state``
    when ``tick`` is None. None when there is no such state."""
    record = as_dict(record)
    if tick is None:
        return record.get("final_home_state")
    for snapshot in as_list(record.get("snapshots")):
        if isinstance(snapshot, dict) and snapshot.get("tick") == tick:
            return snapshot.get("state")
    return None


# -- the diff -----------------------------------------------------------------------

def touched_devices(execution: Any) -> Set[str]:
    """Device ids an executed action reached: the device in each successful action's url, plus
    the name's prefix (HomeBench names are ``<device>.<attribute>``). A failed action changed
    nothing, so it is not counted."""
    touched: Set[str] = set()
    for action in as_list(as_dict(execution).get("actions")):
        action = as_dict(action)
        if not action.get("success"):
            continue
        match = ACTION_URL.search(str(action.get("url") or ""))
        if match:
            touched.add(match.group(1))
        name = action.get("name")
        if isinstance(name, str) and "." in name:
            touched.add(name.split(".", 1)[0])
    return touched


def _cause(suite: str, touched: bool, attribute: Optional[str]) -> str:
    """Why a value changed: see the module docstring for the rule per suite."""
    if suite == SIMUHOME:
        if not touched:
            return CAUSE_DRIFT
        if attribute and attribute.endswith(DRIFT_ATTRIBUTE_SUFFIXES):
            return CAUSE_DRIFT
        return CAUSE_AGENT
    return CAUSE_AGENT if touched else CAUSE_UNATTRIBUTED


def _device_index(home: Dict[str, Any]) -> Dict[tuple, Dict[str, Any]]:
    """``{(room, device_id): device}`` of a state, for a lookup by identity."""
    index: Dict[tuple, Dict[str, Any]] = {}
    for room, body in as_dict(home.get("rooms")).items():
        for device in as_list(as_dict(body).get("devices")):
            if isinstance(device, dict):
                index[(room, device.get("device_id"))] = device
    return index


def diff_states(initial: Any, final: Any, execution: Any, suite: str) -> Optional[Dict[str, Any]]:
    """What changed between two home states, or None when either is not a state.

    ``devices`` lists, per changed device, its changed attributes with ``before``, ``after``
    and ``cause``; ``room_state`` the changed room-level values (temperature, humidity, ...);
    ``added_devices`` / ``removed_devices`` any device present on one side only (the scan
    found none). ``summary`` counts changes per cause.
    """
    if not isinstance(initial, dict) or not isinstance(final, dict):
        return None
    touched = touched_devices(execution)
    before_index, after_index = _device_index(initial), _device_index(final)
    # 1. Attribute changes on the devices both states have.
    devices: List[Dict[str, Any]] = []
    for key, before in before_index.items():
        after = after_index.get(key)
        if after is None:
            continue
        was, now = as_dict(before.get("attributes")), as_dict(after.get("attributes"))
        is_touched = key[1] in touched
        changes = [{"attribute": attr, "before": was.get(attr), "after": now.get(attr),
                    "cause": _cause(suite, is_touched, attr)}
                   for attr in list(was) + [a for a in now if a not in was]
                   if was.get(attr) != now.get(attr)]
        if changes:
            devices.append({"room": key[0], "device_id": key[1],
                            "device_type": after.get("device_type"),
                            "touched_by_agent": is_touched, "changes": changes})
    # 2. Room-level values (``state``): drift in SimuHome, unexplained in HomeBench.
    room_state: List[Dict[str, Any]] = []
    for room, body in as_dict(initial.get("rooms")).items():
        was = as_dict(as_dict(body).get("state"))
        now = as_dict(as_dict(as_dict(final.get("rooms")).get(room)).get("state"))
        for name in list(was) + [n for n in now if n not in was]:
            if was.get(name) != now.get(name):
                room_state.append({"room": room, "key": name, "before": was.get(name),
                                   "after": now.get(name),
                                   "cause": _cause(suite, False, None)})
    # 3. Devices on one side only, and the totals per cause.
    added = [k[1] for k in after_index if k not in before_index]
    removed = [k[1] for k in before_index if k not in after_index]
    causes = [c["cause"] for d in devices for c in d["changes"]] + \
             [r["cause"] for r in room_state]
    return {"devices": devices, "room_state": room_state, "added_devices": added,
            "removed_devices": removed,
            "summary": {"changed_devices": len(devices),
                        "changed_attributes": sum(len(d["changes"]) for d in devices),
                        "room_state_changes": len(room_state),
                        CAUSE_AGENT: causes.count(CAUSE_AGENT),
                        CAUSE_DRIFT: causes.count(CAUSE_DRIFT),
                        CAUSE_UNATTRIBUTED: causes.count(CAUSE_UNATTRIBUTED),
                        "added_devices": len(added), "removed_devices": len(removed)}}
