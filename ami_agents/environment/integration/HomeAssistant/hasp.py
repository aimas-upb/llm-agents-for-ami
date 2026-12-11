#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import json
import asyncio
import contextlib
import urllib.parse
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import httpx
import uvicorn
import websockets
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, JSONResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware

from rdflib import BNode, Graph, Literal, RDF, URIRef
from rdflib.namespace import XSD

from http import HTTPStatus
from hasp_utils import (Affordance, HomeAssistantWS, HomeAssistantRDF, HomeAssistantREST,
                        affordance_keys, get_metadata_attributes,
                        get_operational_attributes, get_supported_service_fields,
                        is_service_supported_for_entity, slugify,
                        validate_service_payload_for_entity)
from hasp_cache import HASPGraphCache, UnknownAffordance
import hasp_semantics
import hasp_settings
from hasp_utils import entity_field_options
from hasp_namespaces import (HCTL, HMAS, HTV, JACAMO, JS, QUDT, SCHEMA, SOSA, SSN, TD,
                             TDSOSA, UNIT, WEBSUB, WOTSEC)

# Re-read semantic_mappings.yaml and the home's SEMANTIC_CONFIG.
reload_semantics = hasp_semantics.reload

BASE_FALLBACK = "http://localhost:8080/"
WEBHOOK_VERIFY_TIMEOUT = 5.0

# XSD value type URIs for event payloads
XSD_BOOL   = str(XSD.boolean)
XSD_INT    = str(XSD.integer)
XSD_DOUBLE = str(XSD.double)
XSD_STRING = str(XSD.string)

# ---------------- Config & App -----------------
# Which home HASP maps (HA address and token, areas, IRI base, clock, semantic
# config) is set by configure(), not when this file is imported. Until then the
# values below are empty; `python hasp.py --profile <name>` configures before
# serving (see main), and `uvicorn hasp:app` on startup, from the profile
# HASP_PROFILE names (see _startup_cache).
SETTINGS: Optional[hasp_settings.HaspSettings] = None
HA_URL = ""
HA_TOKEN = ""
HA_BASE_URL = ""
AREAS: set = set()  # allowed area_ids; empty: all
BASE_WS_URI = ""  # e.g., https://example.org/ws/lab
# The HA entity whose state is the home's clock (an ISO timestamp), served at
# GET /_clock -- e.g. a simulator's sensor.sim_time. Empty: no clock is served.
CLOCK_ENTITY = ""
ha_client: Optional[HomeAssistantWS] = None
ha_rest: Optional[HomeAssistantREST] = None


def configure(settings: hasp_settings.HaspSettings) -> None:
    """Point HASP at one home: store `settings` in the module values the
    routes read, and build the Home Assistant clients from them.

    Raises RuntimeError when the settings carry no Home Assistant token, since
    HASP can map nothing without one. Called by main() with the --profile
    settings, or on startup with those of HASP_PROFILE; tests call it with
    their own.
    """
    global SETTINGS, HA_URL, HA_TOKEN, HA_BASE_URL, AREAS, BASE_WS_URI
    global CLOCK_ENTITY, ha_client, ha_rest

    # 1. Refuse a home HASP cannot reach.
    if not settings.ha_token:
        raise RuntimeError("HA_TOKEN env var required (set it in .env, or in the profile's hasp: block)")

    # 2. The values the routes and the mapping read.
    SETTINGS = settings
    HA_URL = settings.ha_url
    HA_TOKEN = settings.ha_token
    HA_BASE_URL = settings.ha_base_url
    AREAS = settings.areas
    BASE_WS_URI = settings.base_ws_uri
    CLOCK_ENTITY = settings.clock_entity

    # 3. A profile is also the home's semantic config: type the TDs with it.
    if settings.profile_path is not None:
        hasp_semantics.configure(settings.semantic_config)

    # 4. The Home Assistant clients for this home.
    ha_client = HomeAssistantWS(HA_URL, HA_TOKEN)
    ha_rest = HomeAssistantREST(HA_BASE_URL, HA_TOKEN)


GRAPH_SNAPSHOT_DIR = os.path.join(os.path.dirname(__file__), "graph_snapshots")
subscriptions: Dict[str, Dict[str, Any]] = {}

app = FastAPI(title="HASP")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def _get_graph_cache() -> HASPGraphCache:
    cache = getattr(app.state, "graph_cache", None)
    if cache is None:
        raise RuntimeError("Graph cache not initialized")
    return cache


async def _ensure_graph_cache() -> HASPGraphCache:
    cache = getattr(app.state, "graph_cache", None)
    expected_base = BASE_WS_URI.rstrip("/") + "/"
    expected_areas = set(AREAS)
    cache_stale = (
        cache is None
        or getattr(cache, "ws_client", None) is not ha_client
        or getattr(cache, "rest_client", None) is not ha_rest
        or getattr(cache, "base_uri", None) != expected_base
        or getattr(cache, "allowed_workspaces", None) != expected_areas
    )
    if cache_stale:
        cache = HASPGraphCache(
            ws_client=ha_client,
            rest_client=ha_rest,
            base_uri=expected_base,
            allowed_workspaces=expected_areas,
            artifact_builder=_build_cached_artifact_ttl,
        )
        app.state.graph_cache = cache
        await cache.refresh()
    return cache


def _ttl_for_request(ttl: str, request: Request, cache: HASPGraphCache) -> str:
    request_base = str(request.base_url)
    cache_base = getattr(cache, "base_uri", BASE_WS_URI.rstrip("/") + "/")
    if cache_base == request_base:
        return ttl
    normalized_cache_base = cache_base.rstrip("/")
    normalized_request_base = request_base.rstrip("/")
    rewritten = ttl.replace(cache_base, request_base)
    if normalized_cache_base != normalized_request_base:
        rewritten = rewritten.replace(normalized_cache_base, normalized_request_base)
    return rewritten


def _sanitize_service_payload(
    payload: Dict[str, Any],
    service_definition: Optional[Dict[str, Any]],
    *,
    entity_id: str,
) -> Tuple[Dict[str, Any], List[str]]:
    fields = (service_definition or {}).get("fields") or {}
    allowed_fields = {key for key in fields if isinstance(key, str)}
    sanitized = {key: value for key, value in payload.items() if key in allowed_fields}
    sanitized["entity_id"] = entity_id
    dropped = sorted(
        key for key in payload
        if key != "entity_id" and key not in allowed_fields
    )
    return sanitized, dropped

@app.on_event("shutdown")
async def _shutdown():
    """Stop the HA sync task and close the HA clients (none if HASP was
    never configured)."""
    # 1. The state sync task, if it was started.
    task = getattr(app.state, "sync_task", None)
    if task:
        print("Shutting down HA state sync task...")
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await task
    # 2. The clients, if configure() built them.
    if ha_client is not None:
        await ha_client.close()
    if ha_rest is not None:
        await ha_rest.close()

# ---------------- Helpers -----------------
def _sanitize_unit(unit: Optional[str]) -> Optional[str]:
    """Sanitize unit for use in action names/URLs.
    Maps common symbols and strips non-alphanumerics; returns lowercased token.
    """
    if not unit:
        return None
    mapping = {
        "°C": "degc",
        "°F": "degf",
        "%": "percent",
        "µg/m³": "ugm3",
        "μg/m³": "ugm3",
        "kWh": "kwh",
        "W": "w",
        "Wh": "wh",
        "V": "v",
        "A": "a",
        "lx": "lx",
    }
    if unit in mapping:
        return mapping[unit]
    # generic: keep letters/numbers only
    return "".join(ch for ch in unit if ch.isalnum()).lower() or None


def _camel_token(token: str) -> str:
    token = "".join(ch if ch.isalnum() else " " for ch in token)
    return "".join(part.capitalize() for part in token.split())

def _sensor_action_name(device_class: Optional[str], unit: Optional[str]) -> Optional[str]:
    """Build camelCase action name:
    - With device class: get<DeviceClass>In<Unit>
    - Without device class: getIn<Unit>
    Returns None if unit is missing/empty.
    """
    su_raw = _sanitize_unit(unit)
    if not su_raw:
        return None
    unit_cc = _camel_token(su_raw)
    dc = (device_class or "").strip()
    if dc:
        dc_cc = _camel_token(dc)
        return f"get{dc_cc}In{unit_cc}"
    return f"getIn{unit_cc}"


def _entity_display_name(entity: Optional[Dict[str, Any]], devices_by_id: Dict[str, Dict[str, Any]]) -> str:
    if not entity:
        return ""
    for key in ("name", "original_name"):
        val = entity.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    object_id = ""
    ent_id = entity.get("entity_id", "")
    if isinstance(ent_id, str) and "." in ent_id:
        object_id = ent_id.split(".", 1)[1]
    device = devices_by_id.get(entity.get("device_id"))
    device_name = (device or {}).get("name") if isinstance(device, dict) else None
    if device_name and object_id:
        return f"{device_name}.{object_id}"
    if device_name:
        return device_name
    return object_id or ent_id or "artifact"


def _sensor_action_names(device_class: Optional[str], unit: Optional[str]) -> List[str]:
    """Return canonical + fallback action names for numeric sensors."""
    names: List[str] = []
    for candidate in (
        _sensor_action_name(device_class, unit),
        _sensor_action_name(None, unit),
    ):
        if candidate and candidate not in names:
            names.append(candidate)
    return names


def _binary_sensor_action_names(device_class: Optional[str]) -> List[str]:
    """Return action names for binary sensors."""
    names: List[str] = []
    dc = (device_class or "").strip()
    if dc:
        names.append(f"get{_camel_token(dc)}State")
    names.append("getBinarySensorState")
    return names


def _canonical_label(label: str) -> str:
    return "".join(ch for ch in label.lower() if ch.isalnum())


def _normalize_workspace_id(area_id: Optional[str]) -> Optional[str]:
    if not area_id:
        return None
    if not AREAS:
        return area_id
    for ws in AREAS:
        if area_id == ws or area_id.startswith(ws + "_"):
            return ws
    return area_id


def _area_matches(workspace_id: str, candidate: Optional[str]) -> bool:
    if not candidate:
        return False
    if candidate == workspace_id:
        return True
    if candidate.startswith(workspace_id + "_"):
        return True
    norm = _normalize_workspace_id(candidate)
    return bool(norm and norm == workspace_id)


def _workspace_allowed(area_id: Optional[str]) -> bool:
    if not AREAS:
        return True
    normalized = _normalize_workspace_id(area_id)
    return bool(normalized and normalized in AREAS)


def _entity_matches_workspace(entity_id: Optional[str], workspace_id: str) -> bool:
    if not entity_id or "." not in entity_id:
        return False
    object_id = entity_id.split(".", 1)[1]
    return object_id.startswith(workspace_id + "_") or object_id.startswith(workspace_id)


def _format_climate_state(state: Dict[str, Any]) -> Dict[str, Any]:
    attrs = state.get("attributes", {}) if isinstance(state, dict) else {}
    return {
        "state": state.get("state"),
        "currentTemperature": attrs.get("current_temperature"),
        "targetTemperature": attrs.get("temperature"),
        "targetTemperatureLow": attrs.get("target_temp_low"),
        "targetTemperatureHigh": attrs.get("target_temp_high"),
        "hvacAction": attrs.get("hvac_action"),
        "hvacModes": attrs.get("hvac_modes"),
        "presetMode": attrs.get("preset_mode"),
        "availablePresetModes": attrs.get("preset_modes"),
        "minTemperature": attrs.get("min_temp"),
        "maxTemperature": attrs.get("max_temp"),
        "targetTemperatureStep": attrs.get("target_temp_step"),
    }


# -- the room's environment in an artifact's TD -------------------------------
#
# Which variable a property observes or an action moves is decided by
# hasp_semantics (homeont's environment classes + the home's overrides); these
# emit it the way SimuHome's td_builder does, so the agents' queries -- `?place
# homeont:hasEnvironment ?env . ?env ssn:hasProperty ?var`, `?actuation
# sosa:actsOnProperty ?var` -- find the same shapes on both.

# HA domains whose entities change something: an artifact with one is a
# saref:Actuator, as SimuHome types its controllable devices.
_ACTUATOR_DOMAINS = {"light", "cover", "climate", "humidifier", "fan", "switch",
                     "media_player", "vacuum", "lock", "alarm_control_panel", "valve"}
# HA domains whose entities are measuring instruments: an artifact with one that
# observes a room variable is also a saref:Sensor (a thermostat observing the
# air is a sosa:Sensor only, as SimuHome's air conditioner is).
_SENSOR_DOMAINS = {"sensor", "binary_sensor"}


def _domain_is_actuator(domain: str) -> bool:
    """True for the HA domains whose entities can be commanded."""
    return domain in _ACTUATOR_DOMAINS


def _area_for(workspace_id: str) -> Dict[str, Any]:
    """The HA area a workspace is, from the graph cache; a bare stand-in
    (its id as its name) before the cache has loaded."""
    cache = getattr(app.state, "graph_cache", None)
    area = (getattr(cache, "areas_by_id", {}) or {}).get(workspace_id) if cache else None
    return area or {"area_id": workspace_id, "name": workspace_id}


def _variable_node(rdf: HomeAssistantRDF, workspace_id: str,
                   variable: hasp_semantics.Variable) -> URIRef:
    """The variable's IRI in this document, with its class and environment;
    an environment other than the room's is described here too, since no
    place in the document leads to it."""
    if variable.environment != hasp_semantics.ROOM_ENVIRONMENT:
        declared = hasp_semantics.current().environments().get(variable.environment) or {}
        hasp_semantics.add_environment(rdf.g, rdf.base, workspace_id,
                                       variable.environment, declared.get("label"))
    return hasp_semantics.link_variable(rdf.g, rdf.base, workspace_id, variable)


def _add_observation(rdf: HomeAssistantRDF, art: URIRef, prop: BNode, workspace_id: str,
                     variable: hasp_semantics.Variable, domain: str) -> None:
    """A property that reads a room variable: the device observes it.

    As SimuHome's ambient sensor: the artifact `sosa:observes` the variable
    (and the variable `sosa:isObservedBy` it); the property affordance is the
    device's own reading of it -- an observable property of the variable's
    environment, with the variable's quantity kind and unit.
    """
    # 1. The device observes the environment's variable.
    node = _variable_node(rdf, workspace_id, variable)
    environment = hasp_semantics.environment_uri(rdf.base, workspace_id, variable.environment)
    rdf.g.add((art, SOSA.observes, node))
    rdf.g.add((node, SOSA.isObservedBy, art))
    rdf.g.add((art, RDF.type, SOSA.Sensor))
    if domain in _SENSOR_DOMAINS:
        rdf.g.add((art, RDF.type, hasp_semantics.SAREF.Sensor))

    # 2. Its reading is an observation affordance of that environment.
    rdf.g.add((prop, RDF.type, TDSOSA.ObservablePropertyAffordance))
    rdf.g.add((prop, RDF.type, SOSA.ObservableProperty))
    rdf.g.add((prop, SOSA.isObservedBy, art))
    rdf.g.add((prop, SSN.isPropertyOf, environment))
    if variable.cls.quantity_kind is not None:
        rdf.g.add((prop, QUDT.hasQuantityKind, variable.cls.quantity_kind))
    if variable.cls.unit is not None:
        rdf.g.add((prop, QUDT.unit, variable.cls.unit))


def _add_effect(rdf: HomeAssistantRDF, art: URIRef, action: BNode, workspace_id: str,
                actuation: URIRef, variable: hasp_semantics.Variable,
                direction: Optional[str]) -> None:
    """An action that moves a room variable, as SimuHome's `_action_effects`.

    The actuation `sosa:actsOnProperty` the variable, and says which way when
    the direction is known (`tdsosa:increases/decreasesObservableProperty`),
    otherwise only that it affects it; the artifact's feature of interest is
    the variable's environment.
    """
    # 1. The actuation and the variable it acts on.
    node = _variable_node(rdf, workspace_id, variable)
    rdf.g.add((action, TDSOSA.hasEffectActuation, actuation))
    rdf.g.add((actuation, RDF.type, SOSA.Actuation))
    rdf.g.add((actuation, SOSA.actsOnProperty, node))

    # 2. Which way it moves it, when that is known.
    if direction == "increase":
        rdf.g.add((actuation, RDF.type, TDSOSA.IncreasingActuation))
        rdf.g.add((actuation, TDSOSA.increasesObservableProperty, node))
    elif direction == "decrease":
        rdf.g.add((actuation, RDF.type, TDSOSA.DecreasingActuation))
        rdf.g.add((actuation, TDSOSA.decreasesObservableProperty, node))
    else:
        rdf.g.add((actuation, TDSOSA.affectsObservableProperty, node))

    # 3. What the device acts on: that environment.
    rdf.g.add((art, SOSA.hasFeatureOfInterest,
               hasp_semantics.environment_uri(rdf.base, workspace_id, variable.environment)))


@app.get("/", response_class=Response,
         responses={200: {"content": {"text/turtle": {}}}})
async def get_platform(request: Request):
    """Get the HypermediaMASPlatform representation."""
    try:
        cache = await _ensure_graph_cache()
        ttl = await cache.get_platform_ttl()
        return Response(_ttl_for_request(ttl, request, cache), media_type="text/turtle")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

@app.get("/workspaces", response_class=Response,
         responses={200: {"content": {"text/turtle": {}}}})
async def list_workspaces(request: Request):
    try:
        cache = await _ensure_graph_cache()
        ttl = await cache.get_workspaces_ttl()
        return Response(_ttl_for_request(ttl, request, cache), media_type="text/turtle")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

def _infer_value_and_type(state: str) -> Tuple[Any, str]:
    if state in ("on", "off"):
        return (state == "on"), XSD_BOOL
    try:
        i = int(state)
        return i, XSD_INT
    except Exception:
        pass
    try:
        f = float(state)
        return f, XSD_DOUBLE
    except Exception:
        pass
    return state, XSD_STRING


def _workspace_topic(workspace_id: str) -> str:
    return f"{BASE_WS_URI.rstrip('/')}/workspaces/{workspace_id}"


def _artifact_topic(workspace_id: str, artifact_slug: str) -> str:
    return f"{BASE_WS_URI.rstrip('/')}/workspaces/{workspace_id}/artifacts/{artifact_slug}#artifact"


def _subscription_id(topic: str, callback_url: str) -> str:
    return f"{topic}-{callback_url}"


def _subscription_is_active(subscription: Dict[str, Any]) -> bool:
    lease_seconds = subscription.get("lease_seconds")
    timestamp = subscription.get("timestamp")
    if not lease_seconds:
        return True
    if not isinstance(timestamp, (int, float)):
        return False
    return (asyncio.get_event_loop().time() - timestamp) < lease_seconds


def _prune_expired_subscriptions() -> None:
    expired = [
        sub_id for sub_id, sub in subscriptions.items()
        if not _subscription_is_active(sub)
    ]
    for sub_id in expired:
        subscriptions.pop(sub_id, None)


async def _ws_handshake(url: str, token: str):
    ws = await websockets.connect(url)
    msg = json.loads(await ws.recv())
    if msg.get("type") != "auth_required":
        raise RuntimeError("Unexpected handshake")
    await ws.send(json.dumps({"type": "auth", "access_token": token}))
    msg = json.loads(await ws.recv())
    if msg.get("type") != "auth_ok":
        reason = msg.get("message") or msg.get("type") or "unknown auth error"
        raise RuntimeError(f"Auth failed for HA_URL={url}: {reason}")
    return ws


async def _verify_callback_intent(
    callback_url: str,
    *,
    mode: str,
    topic: str,
    lease_seconds: Optional[int] = None,
) -> None:
    challenge = str(uuid.uuid4())
    verify_params = {
        "hub.mode": mode,
        "hub.topic": topic,
        "hub.callback": callback_url,
        "hub.challenge": challenge,
    }
    if lease_seconds:
        verify_params["hub.lease_seconds"] = str(lease_seconds)
    try:
        async with httpx.AsyncClient(timeout=WEBHOOK_VERIFY_TIMEOUT, follow_redirects=True) as client:
            response = await client.get(callback_url, params=verify_params)
            response.raise_for_status()
            if response.text != challenge:
                raise HTTPException(status_code=409, detail="Intent verification challenge response mismatch")
    except HTTPException:
        raise
    except httpx.RequestError as exc:
        raise HTTPException(status_code=412, detail=f"Intent verification failed: Network error connecting to callback URL: {exc}") from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=412, detail=f"Intent verification failed: HTTP error from callback URL: {exc}") from exc


async def _register_subscription(
    *,
    topic: str,
    callback_url: str,
    lease_seconds: Optional[int],
    subscription_type: str,
    secret: Optional[str] = None,
) -> str:
    await _verify_callback_intent(
        callback_url,
        mode="subscribe" if subscription_type != "unsubscribe" else "unsubscribe",
        topic=topic,
        lease_seconds=lease_seconds,
    )
    subscription_id = _subscription_id(topic, callback_url)
    subscriptions[subscription_id] = {
        "topic": topic,
        "callback": callback_url,
        "lease_seconds": lease_seconds,
        "secret": secret,
        "timestamp": asyncio.get_event_loop().time(),
        "type": subscription_type,
    }
    return subscription_id


def _extract_hub_request(payload: Dict[str, Any]) -> Tuple[str, str, str, Optional[int], Optional[str]]:
    hub_mode = payload.get("hub.mode") or payload.get("mode")
    hub_topic = payload.get("hub.topic") or payload.get("topic")
    hub_callback = payload.get("hub.callback") or payload.get("callback") or payload.get("callbackUrl")
    raw_lease = payload.get("hub.lease_seconds") or payload.get("lease_seconds")
    hub_secret = payload.get("hub.secret") or payload.get("secret")
    lease_seconds = None
    if raw_lease not in (None, ""):
        try:
            lease_seconds = int(raw_lease)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="hub.lease_seconds must be an integer") from exc
    if not all([hub_mode, hub_topic, hub_callback]):
        raise HTTPException(
            status_code=400,
            detail="Missing required parameters: hub.mode, hub.topic, hub.callback",
        )
    return str(hub_mode), str(hub_topic), str(hub_callback), lease_seconds, hub_secret


async def _iter_notification_targets(entity_id: str) -> List[Dict[str, Any]]:
    """Every active subscription a change of `entity_id` must reach: those on
    the workspace topic and those on the topic of the artifact (device) that
    holds the entity, once per callback and topic, with the names the
    notification carries (including the property that reads the state)."""
    # 1. Where the entity is published: its device's artifact, per workspace.
    cache = _get_graph_cache()
    contexts = await cache.get_entity_contexts(entity_id)
    if not contexts:
        return []
    # 2. The live subscriptions on those topics, each callback once per topic.
    _prune_expired_subscriptions()
    notifications: List[Dict[str, Any]] = []
    seen: set[Tuple[str, str]] = set()
    for context in contexts:
        for topic in (context["workspace_topic"], context["artifact_topic"]):
            for sub in subscriptions.values():
                if sub.get("topic") != topic or not _subscription_is_active(sub):
                    continue
                key = (sub["callback"], topic)
                if key in seen:
                    continue
                seen.add(key)
                notifications.append(
                    {
                        "callback": sub["callback"],
                        "topic": topic,
                        "workspace_id": context["workspace_id"],
                        "artifact_uri": context["artifact_uri"],
                        "artifact_title": context["artifact_title"],
                        "affordance": context.get("affordance", ""),
                    }
                )
    return notifications


async def _notify_subscribers_for_entity(
    entity_id: str,
    new_state: Optional[Dict[str, Any]],
    timestamp: Optional[str],
) -> None:
    """POST one entity's new state to every subscriber of its workspace or its
    device's artifact (`_iter_notification_targets`); a failing callback is
    logged and skipped, never raised to HA's event loop."""
    # 1. Who to tell, and what every notification shares.
    notifications = await _iter_notification_targets(entity_id)
    if not notifications:
        return
    payload = {
        "entityId": entity_id,
        "timestamp": timestamp or "",
        "state": (new_state or {}).get("state"),
        "attributes": (new_state or {}).get("attributes", {}),
    }
    # 2. One POST per subscriber, with its topic and the artifact's names.
    async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
        for target in notifications:
            body = {
                **payload,
                "topic": target["topic"],
                "workspaceId": target["workspace_id"],
                "artifactUri": target["artifact_uri"],
                "artifactTitle": target["artifact_title"],
                # The device's property that reads this entity's state.
                "affordance": target["affordance"],
            }
            try:
                response = await client.post(
                    target["callback"],
                    json=body,
                    headers={"Content-Type": "application/json"},
                )
                response.raise_for_status()
            except Exception as exc:
                print(f"Notification failed for {entity_id} -> {target['callback']}: {exc}")


async def _process_state_changed_event(event: Dict[str, Any]) -> None:
    data = event.get("data", {}) if isinstance(event, dict) else {}
    entity_id = data.get("entity_id")
    if not entity_id:
        return
    new_state = data.get("new_state") or None
    state_value = (new_state or {}).get("state")
    cache = getattr(app.state, "graph_cache", None)
    if cache is None:
        return
    if state_value in (None, "unknown", "unavailable"):
        await cache.apply_state_change(entity_id, None)
        await _notify_subscribers_for_entity(entity_id, None, event.get("time_fired"))
        return
    await cache.apply_state_change(entity_id, new_state)
    await _notify_subscribers_for_entity(entity_id, new_state, event.get("time_fired"))


async def _ha_state_sync_task() -> None:
    print("Starting HA state sync task")
    while True:
        ws = None
        try:
            ws = await _ws_handshake(HA_URL, HA_TOKEN)
            await ws.send(json.dumps({"id": 100, "type": "subscribe_events", "event_type": "state_changed"}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("type") != "event":
                    continue
                event = msg.get("event", {})
                if event.get("event_type") != "state_changed":
                    continue
                await _process_state_changed_event(event)
        except asyncio.CancelledError:
            print("HA state sync task cancelled")
            break
        except Exception as exc:
            print(f"HA state sync error: {exc}; reconnecting in 3s...")
            await asyncio.sleep(3)
        finally:
            if ws is not None:
                with contextlib.suppress(Exception):
                    await ws.close()


def _build_cached_artifact_ttl(
    workspace_id: str,
    safe_name: str,
    artifact_label: str,
    device_entities: List[Dict[str, Any]],
    state_map: Dict[str, Dict[str, Any]],
    device: Dict[str, Any],
    display_label: Optional[str] = None,
) -> Tuple[str, Dict[str, Affordance]]:
    """The Thing Description of one artifact (one HA device and all its
    entities), as Turtle, and its affordance map (name -> `Affordance`).

    What it carries, in order: the Thing and its registry metadata; what the
    device is (its homeont class and label) and where it is (`isLocatedIn` the
    room's place, which has the room's environment); per entity, one action
    per HA service it supports, typed with its command class, and -- when the
    service moves a room variable -- its effect actuation; per entity, one
    property for its state and one per attribute, typed with its property
    class, and -- when that class is an environment variable -- the device's
    observation of it; the `saref:actsUpon` links from actions to the
    properties they change; the JaCaMo and WebSub actions every artifact has.

    Affordances are named from the entity's key (`affordance_keys`: object id
    minus the device prefix, the domain when nothing is left): the state is
    `<key>`, an attribute `<key>_<attribute>`, an action `<key>_<service>`.
    Every form targets HASP's own routes (`.../properties/<name>`,
    `.../actions/<name>`); the map records which entity and service each
    name stands for.

    Example, the lab308e desk lamp (device `desk_lamp_308e`, one entity
    `light.desk_lamp_308e`, key `light`): `homeont:DimmableLight`,
    `saref:Actuator`, `isLocatedIn` the study room; `light_turn_on` increases
    `desk_illuminance` (the home gives the lamp `zone: desk`); `light` is its
    `homeont:DimmableLightOnOff`, `light_brightness` its brightness.
    """
    # 1. The Thing, its IRIs, and the prefixes its document uses.
    rdf = HomeAssistantRDF(BASE_WS_URI)
    aid = workspace_id
    ws = URIRef(f"{rdf.base}workspaces/{aid}#workspace")
    art_dir = URIRef(f"{rdf.base}workspaces/{aid}/artifacts/")
    art = URIRef(f"{art_dir}{safe_name}#artifact")
    artifact_path = f"{rdf.base}workspaces/{aid}/artifacts/{safe_name}"

    for prefix, ns in {
        "sosa": SOSA,
        "ssn": SSN,
        "qudt": QUDT,
        "unit": UNIT,
        "tdsosa": TDSOSA,
        "saref": hasp_semantics.SAREF,
    }.items():
        rdf.g.bind(prefix, ns)

    rdf.g.add((art, RDF.type, TD.Thing))
    rdf.g.add((art, RDF.type, HMAS.Artifact))
    rdf.g.add((art, TD.title, Literal(artifact_label)))
    # `td:title` is the stable instance name (the slug); HA's display name,
    # which a user may change, is `schema:name`.
    rdf.g.add((art, SCHEMA.name, Literal(display_label or artifact_label)))

    # 2. Thing-level device metadata, straight from the Home Assistant device
    # registry (`config/device_registry/list`). A fact about the device, not an
    # interaction with it, so it annotates the Thing rather than joining its
    # affordance set. A field the registry leaves unset stays absent from the
    # graph -- in RDF a missing fact is the absence of a triple.
    rdf.g.bind("schema", SCHEMA)
    for field, predicate in (("manufacturer", SCHEMA.manufacturer),
                             ("model", SCHEMA.model)):
        value = (device or {}).get(field)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            rdf.g.add((art, predicate, Literal(text)))
    domains = {e["entity_id"].split(".")[0] for e in device_entities if e.get("entity_id")}

    # 3. The homeont semantic layer (semantic_mappings.yaml + SEMANTIC_CONFIG):
    #    what the device is and where it is; below, what each affordance is.
    semantics = hasp_semantics.current()
    device_name = (device or {}).get("name") or artifact_label
    semantic_entities = {
        e["entity_id"]: hasp_semantics.Entity(
            e["entity_id"].split(".")[0],
            (state_map.get(e["entity_id"]) or {}).get("attributes") or {})
        for e in device_entities if e.get("entity_id")
    }
    # A device is typed with every class the home gives it (a 2-in-1 is both
    # an AirPurifier and a Dehumidifier); its kind label names the primary
    # one, and the mapping rules below see them all.
    device_classes = semantics.device_classes(device_name, semantic_entities.values())
    for device_class in device_classes:
        hasp_semantics.add_type(rdf.g, art, device_class)
    hasp_semantics.add_label(rdf.g, art, device_classes[0] if device_classes else None)
    hasp_semantics.add_place_context(rdf.g, rdf.base, _area_for(aid), art)
    # A device group has no environment: its devices observe and move no room
    # variable, whatever their readings are typed as.
    in_group = semantics.group_class(_area_for(aid)) is not None
    if any(_domain_is_actuator(domain) for domain in domains):
        rdf.g.add((art, RDF.type, hasp_semantics.SAREF.Actuator))
    # Each entity's key names its affordances (`affordance_keys`); `claim`
    # registers a name in the artifact's map, falling back to the entity's
    # full id when two would collide, so no name ever routes to two things.
    entity_ids = sorted(semantic_entities)
    keys = affordance_keys(device_name, entity_ids)
    affordances: Dict[str, Affordance] = {}

    def claim(name: str, affordance: Affordance) -> str:
        """Register `name` for `affordance`; returns the name actually used
        (prefixed with the entity id if another affordance already has it)."""
        if name in affordances:
            name = f"{slugify(affordance.entity_id)}_{name}"
        affordances[name] = affordance
        return name

    def friendly(entity_id: str) -> str:
        """How descriptions name an entity: HA's friendly name, not its id."""
        attrs = (state_map.get(entity_id) or {}).get("attributes") or {}
        return str(attrs.get("friendly_name") or keys.get(entity_id) or "entity")

    # Actions are built before the properties they change; `saref:actsUpon`
    # is linked once both exist.
    property_nodes: Dict[Tuple[str, str], BNode] = {}
    pending_acts_upon: List[Tuple[BNode, str, str, str, List[str]]] = []
    sec = BNode()
    rdf.g.add((art, TD.hasSecurityConfiguration, sec))
    rdf.g.add((sec, RDF.type, WOTSEC.NoSecurityScheme))

    # 4. The actions: per entity, one per HA service it supports, with the
    #    room variables it moves (`semantics.effects`).
    svc_by_domain: Dict[str, Dict[str, Dict[str, Any]]] = {}
    graph_cache = getattr(app.state, "graph_cache", None)
    if graph_cache is not None:
        svc_by_domain = {
            dom: (payload.get("services", {}) or {})
            for dom, payload in graph_cache.services_by_domain.items()
        }

    for entity_id in entity_ids:
        domain = entity_id.split(".", 1)[0]
        domain_svcs = svc_by_domain.get(domain, {})
        entity_attrs = (state_map.get(entity_id) or {}).get("attributes") or {}

        for svc_name, definition in sorted(domain_svcs.items()):
            # 4a. Only services that act on an entity of this domain, and
            #     that this entity supports (its features, its climate fields).
            legacy_applies = "entity_id" in (definition.get("fields") or {})
            modern_applies = any(
                domain in (entry.get("domain") or [])
                for entry in (definition.get("target") or {}).get("entity", [])
            )
            if not (legacy_applies or modern_applies):
                continue
            if not is_service_supported_for_entity(domain, svc_name, entity_attrs):
                continue
            all_service_fields = definition.get("fields", {})
            supported_fields = get_supported_service_fields(domain, entity_attrs, all_service_fields)
            if domain == "climate":
                required_fields = {
                    "set_humidity": "humidity",
                    "set_fan_mode": "fan_mode",
                    "set_hvac_mode": "hvac_mode",
                    "set_preset_mode": "preset_mode",
                    "set_swing_mode": "swing_mode",
                }
                required_field = required_fields.get(svc_name)
                if required_field and required_field not in supported_fields:
                    continue

            # 4b. The affordance: named `<key>_<service>`, its form HASP's own
            #     action route; the entity's accepted values (its modes,
            #     presets, options) go into the schema.
            action_name = claim(f"{keys[entity_id]}_{svc_name}",
                                Affordance("service", entity_id, domain, service=svc_name))
            input_schema = rdf._build_input_schema_from_fields(
                supported_fields, entity_field_options(domain, svc_name, entity_attrs),
                domain=domain)
            action_affordance = rdf._add_action(
                art,
                action_name,
                None,
                "POST",
                URIRef(f"{artifact_path}/actions/{urllib.parse.quote(action_name, safe='')}"),
                "application/json",
                input_schema=input_schema,
                description=definition.get("description"),
            )
            if action_affordance is None:
                continue

            # 4c. What it is (its command class), what it changes, and the room
            #     variables it moves.
            hasp_semantics.add_type(
                rdf.g, action_affordance,
                semantics.command_class(device_name, domain, svc_name, name=action_name))
            pending_acts_upon.append((action_affordance, entity_id, domain,
                                      svc_name, list(supported_fields)))
            effects = ([] if in_group else
                       semantics.effects(device_name, domain, svc_name, device_classes))
            for variable, direction in effects:
                actuation_uri = URIRef(
                    f"{artifact_path}/actuations/"
                    f"{urllib.parse.quote(action_name, safe='')}_{variable.name}")
                _add_effect(rdf, art, action_affordance, aid, actuation_uri, variable, direction)

    # 5. A climate entity's whole state, readable in one call.
    for entity_id in entity_ids:
        if not entity_id.startswith("climate.") or entity_id not in state_map:
            continue
        snapshot_name = claim(f"{keys[entity_id]}_get_state",
                              Affordance("climate_snapshot", entity_id, "climate"))
        rdf._add_action(
            art,
            snapshot_name,
            # Reads the climate entity's whole state: a get, not a change.
            hasp_semantics.expand("saref:GetCommand"),
            "POST",
            URIRef(f"{artifact_path}/actions/{urllib.parse.quote(snapshot_name, safe='')}"),
            "application/json",
            output_schema=rdf._build_climate_output_schema(),
        )

    # 6. The properties: each entity's state and attributes, typed, and --
    #    where the type is a room variable -- observed (`_add_observation`).
    def observe(prop: Optional[BNode], prop_class: Optional[str], domain: str) -> None:
        """Link a property to the room variable its class is, if it is one
        (never in a device group, which has no room)."""
        if in_group:
            return
        variable = semantics.variable(device_name, prop_class)
        if prop is not None and variable is not None:
            _add_observation(rdf, art, prop, aid, variable, domain)

    def property_form(name: str) -> URIRef:
        """The form target of a property affordance: HASP's property route."""
        return URIRef(f"{artifact_path}/properties/{urllib.parse.quote(name, safe='')}")

    for entity_id in entity_ids:
        entity_state = state_map.get(entity_id, {})
        if not entity_state:
            continue
        domain = entity_id.split(".", 1)[0]
        key = keys[entity_id]
        entity_attrs = entity_state.get("attributes", {}) if isinstance(entity_state, dict) else {}

        # 6a. The entity's state, as `<key>`; a number for a measurement.
        state_value = entity_state.get("state")
        if state_value and state_value not in ("unknown", "unavailable"):
            unit = entity_attrs.get("unit_of_measurement")
            schema_value = state_value
            if (domain == "sensor" or unit) and isinstance(state_value, str):
                try:
                    schema_value = int(state_value) if "." not in state_value else float(state_value)
                except ValueError:
                    pass
            state_name = claim(key, Affordance("state", entity_id, domain))
            schema = rdf._build_property_schema("state", schema_value, entity_attrs, entity_domain=domain)
            state_prop = rdf._add_property(
                art, state_name, property_form(state_name), output_schema=schema,
                description=f"Current state of {friendly(entity_id)}", observable=True
            )
            state_rule = semantics.property_rule(
                device_name, device_classes,
                hasp_semantics.Entity(domain, entity_attrs), "state", name=state_name) or {}
            state_class = str(state_rule["class"]) if state_rule.get("class") else None
            hasp_semantics.add_type(rdf.g, state_prop, state_class)
            property_nodes[(entity_id, "state")] = state_prop
            observe(state_prop, state_class, domain)
            # The unit the reading is in, as QUDT, on the affordance and its
            # schema: a value given in another unit ("2 kW") is converted to
            # it. It replaces the variable's unit `observe` put there, since
            # this is what the device actually reports.
            qudt_unit = semantics.qudt_unit(unit)
            if qudt_unit is not None:
                rdf.g.set((state_prop, QUDT.unit, qudt_unit))
                rdf.g.set((schema, QUDT.unit, qudt_unit))
            # What the value means beyond its unit (a sign convention), from
            # the profile, after the unit in the schema's description.
            if state_rule.get("description"):
                said = rdf.g.value(schema, JS.description)
                rdf.g.set((schema, JS.description, Literal(
                    f"{said}; {state_rule['description']}" if said
                    else str(state_rule["description"]))))

        if not entity_attrs:
            continue

        # 6b. Its operational attributes, as `<key>_<attribute>`.
        operational_attrs = get_operational_attributes(domain, entity_attrs)
        semantic_entity = hasp_semantics.Entity(domain, entity_attrs)
        emitted = set()
        for attr_name, attr_value in operational_attrs.items():
            if attr_value is None:
                continue
            emitted.add(attr_name)
            prop_name = claim(f"{key}_{attr_name}",
                              Affordance("attribute", entity_id, domain, attribute=attr_name))
            schema = rdf._build_property_schema(attr_name, attr_value, entity_attrs,
                                                entity_domain=domain)
            op_prop = rdf._add_property(
                art, prop_name, property_form(prop_name), output_schema=schema,
                description=f"{attr_name} of {friendly(entity_id)}", observable=True
            )
            op_class = semantics.property_class(
                device_name, device_classes, semantic_entity, attr_name, name=prop_name)
            hasp_semantics.add_type(rdf.g, op_prop, op_class)
            property_nodes[(entity_id, attr_name)] = op_prop
            observe(op_prop, op_class, domain)

        # 6c. Properties the device has by what it supports, whatever HA
        #     reports right now: an off light has no `brightness` attribute,
        #     yet it can be dimmed.
        for rule in semantics.declared_properties(device_name, device_classes, semantic_entity):
            attr_name = str(rule["signal"])
            if attr_name in emitted:
                continue
            emitted.add(attr_name)
            default = rule.get("default")
            prop_name = claim(f"{key}_{attr_name}",
                              Affordance("attribute", entity_id, domain, attribute=attr_name))
            schema = rdf._build_property_schema(
                attr_name, default, {**entity_attrs, attr_name: default},
                entity_domain=domain)
            declared_prop = rdf._add_property(
                art, prop_name, property_form(prop_name), output_schema=schema,
                description=f"{attr_name} of {friendly(entity_id)}", observable=True
            )
            hasp_semantics.add_type(rdf.g, declared_prop, str(rule["class"]))
            property_nodes[(entity_id, attr_name)] = declared_prop
            observe(declared_prop, str(rule["class"]), domain)

        # 6d. Its descriptive attributes and timestamps, as `<key>_metadata`.
        metadata_attrs = get_metadata_attributes(entity_attrs)
        for ts_field in ("last_changed", "last_reported", "last_updated"):
            if ts_field in entity_state:
                metadata_attrs[ts_field] = entity_state[ts_field]
        if metadata_attrs:
            metadata_name = claim(f"{key}_metadata", Affordance("metadata", entity_id, domain))
            metadata_schema = rdf._build_metadata_schema(metadata_attrs)
            rdf._add_property(
                art, metadata_name, property_form(metadata_name), output_schema=metadata_schema,
                description=f"Metadata attributes of {friendly(entity_id)}", observable=False
            )

    # 7. What each action changes: the property affordances of its entity named
    # by its fields or by the `acts_upon` rules in semantic_mappings.yaml.
    for action_affordance, entity_id, domain, svc_name, fields in pending_acts_upon:
        for signal in sorted(semantics.acts_upon(domain, svc_name, fields)):
            target = property_nodes.get((entity_id, signal))
            if target is not None:
                rdf.g.add((action_affordance, hasp_semantics.SAREF.actsUpon, target))

    # 8. The actions every artifact has, its container, and its profile.
    rdf._add_action(art, "getArtifactRepresentation", JACAMO.PerceiveArtifact, "GET",
                    URIRef(f"{rdf.base}workspaces/{aid}/artifacts/{safe_name}"), "application/json")
    rdf._add_action(art, "updateArtifactRepresentation", JACAMO.UpdateArtifact, "PUT",
                    URIRef(f"{rdf.base}workspaces/{aid}/artifacts/{safe_name}"), "application/json")
    rdf._add_action(art, "deleteArtifactRepresentation", JACAMO.DeleteArtifact, "DELETE",
                    URIRef(f"{rdf.base}workspaces/{aid}/artifacts/{safe_name}"), "application/json")
    rdf._add_action(art, "focusArtifact", JACAMO.Focus, "POST",
                    URIRef(f"{rdf.base}workspaces/{aid}/focus"), "application/json")
    rdf._add_action(art, "subscribeToArtifact", WEBSUB.subscribeToArtifact, "POST",
                    URIRef(f"{rdf.base}hub/"), "application/json", "websub")
    rdf._add_action(art, "unsubscribeFromArtifact", WEBSUB.unsubscribeFromArtifact, "POST",
                    URIRef(f"{rdf.base}hub/"), "application/json", "websub")
    rdf.g.add((art, HMAS.isContainedIn, ws))
    rdf.g.add((ws, RDF.type, HMAS.Workspace))
    profile = URIRef(f"{rdf.base}workspaces/{aid}/artifacts/{safe_name}")
    rdf.g.add((profile, RDF.type, HMAS.ResourceProfile))
    rdf.g.add((profile, HMAS.isProfileOf, art))
    return rdf.serialize(), affordances

@app.on_event("startup")
async def _startup_cache():
    """Build the graph cache for the configured home and start the HA state
    sync. Unless already configured (by `python hasp.py`, or a test), HASP
    configures itself here from HASP_PROFILE and the environment."""
    # 1. The home: as configured, else from HASP_PROFILE / the environment.
    if SETTINGS is None:
        configure(hasp_settings.load())
    print(f"HASP settings: {SETTINGS.describe()}")
    # 2. The graph cache and the sync task.
    app.state.graph_cache = HASPGraphCache(
        ws_client=ha_client,
        rest_client=ha_rest,
        base_uri=BASE_WS_URI,
        allowed_workspaces=AREAS,
        artifact_builder=_build_cached_artifact_ttl,
    )
    await app.state.graph_cache.refresh()
    app.state.sync_task = asyncio.create_task(_ha_state_sync_task())


@app.post("/_graph/snapshot")
async def save_graph_snapshot(request: Request):
    payload = await request.json()
    filename = payload.get("filename") if isinstance(payload, dict) else None
    requested_format = payload.get("format") if isinstance(payload, dict) else None
    if not isinstance(filename, str) or not filename.strip():
        raise HTTPException(status_code=400, detail="filename is required")
    filename = filename.strip()
    if filename != os.path.basename(filename) or filename in {".", ".."}:
        raise HTTPException(status_code=400, detail="filename must not contain path components")

    format_aliases = {
        None: "turtle",
        "ttl": "turtle",
        "turtle": "turtle",
        "xml": "xml",
        "rdf/xml": "xml",
        "rdfxml": "xml",
    }
    normalized_format = None
    if requested_format is not None:
        if not isinstance(requested_format, str) or not requested_format.strip():
            raise HTTPException(status_code=400, detail="format must be a non-empty string")
        normalized_format = requested_format.strip().lower()
    rdf_format = format_aliases.get(normalized_format)
    if rdf_format is None:
        raise HTTPException(status_code=400, detail="unsupported format")

    cache = await _ensure_graph_cache()
    os.makedirs(GRAPH_SNAPSHOT_DIR, exist_ok=True)
    output_path = os.path.join(GRAPH_SNAPSHOT_DIR, filename)
    graph_ttl = await cache.serialize_full_graph(rdf_format)
    with open(output_path, "w", encoding="utf-8") as handle:
        handle.write(graph_ttl)
    return {"path": output_path, "filename": filename, "format": rdf_format}


# -- the home's clock ------------------------------------------------------------

def clock_reading(state: Dict[str, Any]) -> Optional[datetime]:
    """The moment an HA timestamp entity's state holds, or None when it holds
    none (unknown, unavailable, not ISO 8601)."""
    value = (state or {}).get("state")
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


@app.get("/_clock")
async def get_clock():
    """The home's current time, from the entity CLOCK_ENTITY names.

    The counterpart of SHTD's `/_shtd/time`: the agents' plan clock
    (`shared/utils/clock.py`, `CLOCK_SOURCE=http CLOCK_URL=<hasp>/_clock`)
    reads `now` from it, so the plan waits in the time the home runs on -- a
    simulator's, sped up, in tests. The agents cannot read HA's API directly
    (their clock sends no token); HASP already holds the state.

    `now` is the entity's wall time at its own UTC offset, in the format the
    agents' clock reads ("YYYY-MM-DD HH:MM:SS"); `iso` keeps the offset.
    404 when no clock entity is configured, or it has no time now.
    """
    # 1. No clock entity: this home serves no clock.
    if not CLOCK_ENTITY:
        raise HTTPException(status_code=404, detail={
            "error": "no_clock", "hint": "set CLOCK_ENTITY to an HA timestamp entity"})
    # 2. Its state, from HASP's cache (kept current by the HA event stream).
    cache = await _ensure_graph_cache()
    moment = clock_reading(cache.entity_state(CLOCK_ENTITY))
    if moment is None:
        raise HTTPException(status_code=404, detail={
            "error": "clock_unavailable", "entity_id": CLOCK_ENTITY})
    return {"now": moment.strftime("%Y-%m-%d %H:%M:%S"), "iso": moment.isoformat(),
            "entity_id": CLOCK_ENTITY}


@app.post("/_graph/refresh-states")
async def refresh_graph_states():
    """Force HASP's Home Assistant state cache to refresh from REST."""
    cache = await _ensure_graph_cache()
    await cache.refresh_states()
    return {"status": "ok"}


@app.post("/_graph/query/actions-affecting-observable-property")
async def query_actions_affecting_observable_property(request: Request):
    payload = await request.json()
    workspace_id = payload.get("workspace_id") if isinstance(payload, dict) else None
    observable_property = payload.get("observable_property") if isinstance(payload, dict) else None
    property_uri = payload.get("property_uri") if isinstance(payload, dict) else None

    if not isinstance(workspace_id, str) or not workspace_id.strip():
        raise HTTPException(status_code=400, detail="workspace_id is required")
    workspace_id = workspace_id.strip()
    if not isinstance(observable_property, str) or not observable_property.strip():
        if not isinstance(property_uri, str) or not property_uri.strip():
            raise HTTPException(status_code=400, detail="observable_property or property_uri is required")
        observable_property = property_uri.strip()
    else:
        observable_property = observable_property.strip()

    cache = await _ensure_graph_cache()
    if not await cache.has_workspace(workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    matches = await cache.query_actions_affecting_observable_property(workspace_id, observable_property)
    return {
        "workspace_id": workspace_id,
        "property_uri": matches.get("property_uri"),
        "target_min": matches.get("target_min"),
        "target_max": matches.get("target_max"),
        "target_unit": matches.get("target_unit", ""),
        "actions": matches.get("actions", []),
    }

@app.post("/_graph/query/action-effects")
async def query_action_effects(request: Request):
    payload = await request.json()
    workspace_id = payload.get("workspace_id") if isinstance(payload, dict) else None
    action_url = payload.get("action_url") if isinstance(payload, dict) else None

    if not isinstance(workspace_id, str) or not workspace_id.strip():
        raise HTTPException(status_code=400, detail="workspace_id is required")
    workspace_id = workspace_id.strip()
    if not isinstance(action_url, str) or not action_url.strip():
        raise HTTPException(status_code=400, detail="action_url is required")
    action_url = action_url.strip()

    cache = await _ensure_graph_cache()
    if not await cache.has_workspace(workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    return await cache.query_action_effects(workspace_id, action_url)

@app.get("/workspaces/{workspace_id}", response_class=Response,
         responses={200: {"content": {"text/turtle": {}}}, 404: {"description": "Not found"}})
async def workspace(workspace_id: str, request: Request):
    try:
        cache = await _ensure_graph_cache()
        if not await cache.has_workspace(workspace_id):
            raise HTTPException(status_code=404, detail="Workspace not found")
        ttl = await cache.get_workspace_ttl(workspace_id)
        return Response(_ttl_for_request(ttl, request, cache), media_type="text/turtle")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

@app.get("/workspaces/{workspace_id}/artifacts", response_class=Response,
         responses={200: {"content": {"text/turtle": {}}}, 404: {"description": "Not found"}})
async def list_artifacts(workspace_id: str, request: Request):
    try:
        cache = await _ensure_graph_cache()
        if not await cache.has_workspace(workspace_id):
            raise HTTPException(status_code=404, detail="Workspace not found")
        ttl = await cache.get_artifacts_ttl(workspace_id)
        return Response(_ttl_for_request(ttl, request, cache), media_type="text/turtle")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

@app.get("/workspaces/{workspace_id}/artifacts/{artifact_name}", response_class=Response,
         responses={200: {"content": {"text/turtle": {}}}, 404: {"description": "Not found"}})
async def get_artifact(workspace_id: str, artifact_name: str, request: Request):
    """The artifact's Thing Description (Turtle).

    `artifact_name` is the artifact's slug, or any name of its device or of
    one of its entities (an old per-entity link still finds the device).
    """
    try:
        cache = await _ensure_graph_cache()
        ttl, _ = await cache.get_artifact_ttl(workspace_id, artifact_name)
        return Response(_ttl_for_request(ttl, request, cache), media_type="text/turtle")
    except KeyError:
        raise HTTPException(status_code=404, detail="Artifact not found")
    except HTTPException:
        raise
    except Exception as exc:
        print(exc)
        raise HTTPException(status_code=500, detail=str(exc))


def _unknown_affordance(exc: KeyError, kind: str) -> HTTPException:
    """The 404 for a request naming no artifact, or no affordance of it; the
    latter lists the names the artifact does have."""
    if isinstance(exc, UnknownAffordance):
        return HTTPException(status_code=404, detail={
            "error": f"unknown_{kind}", "name": exc.name, "available": exc.available})
    return HTTPException(status_code=404, detail="Artifact not found")


# Property affordance endpoint - read property value
@app.get("/workspaces/{workspace_id}/artifacts/{artifact_name}/properties/{property_name}")
async def read_property(workspace_id: str, artifact_name: str, property_name: str):
    """Read one property affordance of an artifact, by the name its TD gives.

    404 when the artifact has no such property, or it has no value now.
    """
    cache = await _ensure_graph_cache()
    # 1. The name must be one of the artifact's properties.
    try:
        _, affordance = await cache.resolve_affordance(workspace_id, artifact_name, property_name)
    except KeyError as exc:
        raise _unknown_affordance(exc, "property")
    if affordance.kind not in ("state", "attribute", "metadata"):
        raise HTTPException(status_code=404, detail=f"'{urllib.parse.unquote(property_name)}' is an action, not a property")

    # 2. Its current value, from the cached HA state.
    try:
        return JSONResponse(await cache.read_property(workspace_id, artifact_name, property_name))
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Property '{urllib.parse.unquote(property_name)}' has no value")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

# Room variable endpoint - read an environment variable of a workspace
@app.get("/workspaces/{workspace_id}/properties/{variable_name}")
async def read_room_property(workspace_id: str, variable_name: str):
    """Read a room variable (`illuminance`, `air_temperature`) of a workspace.

    The form every variable the workspace TD lists as observable points at:
    the value is the current reading of a device that observes it (a sensor
    first). A variable no device observes has no form and gets a 404 here.
    """
    try:
        cache = await _ensure_graph_cache()
        if not await cache.has_workspace(workspace_id):
            raise HTTPException(status_code=404, detail="Workspace not found")
        return JSONResponse(await cache.read_room_property(workspace_id, variable_name))
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail=f"No device observes '{urllib.parse.unquote(variable_name)}' in {workspace_id}")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# Action affordance endpoint - invoke an action by the name its TD gives
@app.post("/workspaces/{workspace_id}/artifacts/{artifact_name}/actions/{action_name}")
async def invoke_action(workspace_id: str, artifact_name: str, action_name: str, request: Request):
    """Invoke one action affordance of an artifact.

    HASP looks the name up in the artifact's affordance map: a `service`
    action becomes that HA service call on its entity (`_call_ha_service`),
    a `climate_snapshot` returns the climate entity's whole state. 404 for a
    name the artifact does not have, listing the names it has.
    """
    cache = await _ensure_graph_cache()
    # 1. What the name routes to.
    try:
        _, affordance = await cache.resolve_affordance(workspace_id, artifact_name, action_name)
    except KeyError as exc:
        raise _unknown_affordance(exc, "action")

    # 2. A climate entity's whole state.
    if affordance.kind == "climate_snapshot":
        climate_state = cache.entity_state(affordance.entity_id)
        if not climate_state:
            raise HTTPException(status_code=404, detail="Climate state not found")
        return JSONResponse(_format_climate_state(climate_state))

    # 3. An HA service on the entity.
    if affordance.kind == "service":
        payload: Dict[str, Any] = {}
        if request.headers.get("content-length") not in (None, "0"):
            with contextlib.suppress(Exception):
                payload = await request.json()
        return await _call_ha_service(cache, workspace_id, artifact_name, affordance,
                                      payload if isinstance(payload, dict) else {})
    raise HTTPException(status_code=404, detail=f"'{urllib.parse.unquote(action_name)}' is a property, not an action")


async def _call_ha_service(cache: HASPGraphCache, workspace_id: str, artifact_name: str,
                           affordance: Affordance, payload: Dict[str, Any]) -> Response:
    """Forward one action to Home Assistant: `affordance.service` on
    `affordance.entity_id`, with the caller's payload reduced to the service's
    declared fields and checked against the entity; then update the cache
    and notify subscribers from HA's result.

    404 when HA no longer has the service or the entity no longer supports
    it, 400 for a payload the entity would reject, 502 when HA fails.
    """
    domain, service, ent = affordance.domain, affordance.service or "", affordance.entity_id

    # 1. The service must still exist, and the entity support it.
    svc = await cache.get_service_definition(domain, service)
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found for domain")
    ent_attrs = cache.entity_state(ent).get("attributes") or {}
    if not is_service_supported_for_entity(domain, service, ent_attrs):
        raise HTTPException(status_code=404, detail="Service not supported by this entity")

    # 2. Only the service's own fields, aimed at this entity, and valid for it.
    payload, dropped_fields = _sanitize_service_payload(payload, svc, entity_id=ent)
    if dropped_fields:
        print(
            f"HASP dropped unsupported service payload fields: domain={domain} service={service} "
            f"entity_id={ent} dropped={dropped_fields}"
        )
    payload_error = validate_service_payload_for_entity(domain, service, ent_attrs, payload)
    if payload_error:
        raise HTTPException(status_code=400, detail=payload_error)

    # 3. The call; a failure reports what HA said.
    print(
        f"HASP forwarding service call: workspace={workspace_id} artifact={artifact_name} "
        f"domain={domain} service={service} entity_id={ent} payload={payload}"
    )
    try:
        result = await ha_rest.call_service(domain, service, payload)
    except httpx.HTTPStatusError as exc:
        response_text = ""
        with contextlib.suppress(Exception):
            response_text = exc.response.text
        detail = {
            "error": "home_assistant_service_call_failed",
            "domain": domain,
            "service": service,
            "artifact_name": artifact_name,
            "entity_id": ent,
            "payload": payload,
            "home_assistant_status": exc.response.status_code if exc.response is not None else None,
            "home_assistant_response": response_text,
        }
        print(
            f"HASP service forward failed: domain={domain} service={service} "
            f"entity_id={ent} status={detail['home_assistant_status']} "
            f"response={response_text}"
        )
        raise HTTPException(status_code=502, detail=detail)

    # 4. HA's new states into the cache, and out to subscribers.
    await cache.apply_service_result(result)
    for item in (result if isinstance(result, list) else [result]):
        if isinstance(item, dict) and item.get("entity_id"):
            await _notify_subscribers_for_entity(
                item["entity_id"],
                item,
                item.get("last_updated") or item.get("last_changed"),
            )
    return Response(content="Action succeeded:")

# Jacamo/WebSub
@app.post("/workspaces/{workspace_id}/focus")
async def focus_workspace(workspace_id: str, request: Request):
    """Subscribe `callbackUrl` to a workspace, or to one artifact of it
    (`artifactName`: its slug, device name or an entity of it). 404 for an
    unknown workspace or artifact; 202 once the callback is verified."""
    # 1. The request: a callback, and optionally the artifact to focus on.
    body = await request.json()
    callback_url = body.get("callbackUrl") if isinstance(body, dict) else None
    artifact_name = body.get("artifactName") if isinstance(body, dict) else None
    if not callback_url:
        raise HTTPException(status_code=400, detail="callbackUrl is required")
    cache = await _ensure_graph_cache()
    if not await cache.has_workspace(workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    # 2. The topic: the workspace's, or the artifact's when one is named.
    topic = _workspace_topic(workspace_id)
    if artifact_name:
        try:
            contexts = await cache.get_artifact_contexts(workspace_id, artifact_name)
        except KeyError:
            contexts = []
        if not contexts:
            raise HTTPException(status_code=404, detail="Artifact not found")
        topic = contexts[0]["artifact_topic"]
    # 3. Verify the callback and record the subscription.
    await _register_subscription(
        topic=topic,
        callback_url=callback_url,
        lease_seconds=None,
        subscription_type="focus",
    )
    return Response(status_code=202, content="Focus succeeded")

@app.post("/hub/")
async def hub(request: Request):
    content_type = request.headers.get("content-type", "")
    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        body = dict(urllib.parse.parse_qsl((await request.body()).decode("utf-8")))
    else:
        body = await request.json()
    hub_mode, hub_topic, hub_callback, lease_seconds, hub_secret = _extract_hub_request(body)
    _prune_expired_subscriptions()
    if hub_mode == "subscribe":
        await _register_subscription(
            topic=hub_topic,
            callback_url=hub_callback,
            lease_seconds=lease_seconds,
            subscription_type="websub",
            secret=hub_secret,
        )
        return Response(status_code=202, content="Subscribed")
    if hub_mode == "unsubscribe":
        await _verify_callback_intent(
            hub_callback,
            mode="unsubscribe",
            topic=hub_topic,
            lease_seconds=lease_seconds,
        )
        removed = subscriptions.pop(_subscription_id(hub_topic, hub_callback), None)
        if removed is None:
            raise HTTPException(status_code=404, detail="No active subscription found for this topic and callback.")
        return Response(status_code=202, content="Unsubscribed")
    raise HTTPException(status_code=400, detail="Invalid hub.mode. Must be 'subscribe' or 'unsubscribe'.")

# PUT/DELETE artifact representation stubs
@app.put("/workspaces/{workspace_id}/artifacts/{artifact_name}")
async def update_artifact_representation(workspace_id: str, artifact_name: str, request: Request):
    _ = await request.json()
    return Response(content="Action succeeded:")

@app.delete("/workspaces/{workspace_id}/artifacts/{artifact_name}")
async def delete_artifact_representation(workspace_id: str, artifact_name: str):
    return Response(content="Action succeeded:")


# ---------------- Script entry -----------------
# Started as a script: `python hasp.py --profile beia`. Last in the file, so
# every route above is registered before the server starts.

LOG_LEVELS = ["critical", "error", "warning", "info", "debug", "trace"]


def main(argv: Optional[List[str]] = None) -> None:
    """Serve HASP for the home named by --profile (a config file beside
    hasp.py, without `.yaml`), on the profile's host and port, at uvicorn's
    --log-level. Without --profile, HASP_PROFILE names it; with neither, the
    environment and .env alone configure HASP."""
    # 1. Arguments.
    parser = argparse.ArgumentParser(
        description="Serve HASP for one home, named by its profile.")
    parser.add_argument("--profile",
                        help="profile name beside hasp.py (for example beia, lab308e) "
                             "or a path; default $HASP_PROFILE")
    parser.add_argument("--log-level", default="info", choices=LOG_LEVELS,
                        help="uvicorn's log level (default info)")
    args = parser.parse_args(argv)

    # 2. The profile's settings; a wrong profile name is a usage error that
    #    lists the known ones.
    try:
        settings = hasp_settings.load(profile=args.profile)
    except hasp_settings.ProfileError as exc:
        parser.error(str(exc))

    # 3. Point HASP at the home and serve it.
    configure(settings)
    uvicorn.run(app, host=settings.host, port=settings.port, log_level=args.log_level)


if __name__ == "__main__":
    main()
