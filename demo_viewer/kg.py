"""
The KG explorer's backend: one RDF resource of the environment's graph,
fetched and laid out for a node-by-node walk.

The environment's platform (HASP or Yggdrasil) serves Turtle: the platform
root, its workspaces, their artifacts. The explorer page asks for one URL at a
time; this module fetches it, parses it with rdflib, and returns its subjects
with their properties, marking which object IRIs can be walked to next.

Example: GET /api/kg/resource?url=http://localhost:8080/
    -> {"url": ..., "subjects": [
          {"iri": "http://localhost:8080/#platform", "types": ["hmas:HypermediaMASPlatform"],
           "properties": [{"predicate": "hmas:hosts", "objects": [
               {"kind": "iri", "value": "http://localhost:8080/workspaces/garaj#workspace",
                "label": "garaj#workspace", "navigable": true}]}, ...]},
          ...]}

A property's form target (for example .../properties/fan_percentage) answers
with the reading itself as plain JSON, not RDF. It is returned as a value:

    GET /api/kg/resource?url=http://localhost:8080/workspaces/garaj/artifacts/blue_air_garage/properties/fan_percentage
    -> {"url": ..., "value": 0, "content_type": "application/json"}

Only URLs on the platform root's own origin are fetched (`profiles.same_origin`),
so the endpoint cannot be used to read other hosts.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List
from urllib.parse import urldefrag

import httpx
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF

from .profiles import same_origin

FETCH_TIMEOUT_S = 15.0
MAX_BNODE_DEPTH = 3
ACCEPT = "text/turtle, application/ld+json;q=0.8, */*;q=0.1"


class KGError(Exception):
    """A resource that cannot be fetched or parsed; the message says why."""


# -- fetching -----------------------------------------------------------------


async def fetch_resource(url: str, platform_root: str) -> Dict[str, Any]:
    """The resource at `url`, laid out for the explorer (see the module docstring).

    Raises KGError for a URL outside the platform's origin, an HTTP error,
    or a body that is not RDF.
    """
    # 1. Only the environment's own graph.
    if not same_origin(url, platform_root):
        raise KGError(f"{url} is not on the platform's origin ({platform_root})")
    document, _fragment = urldefrag(url)

    # 2. Fetch and parse.
    try:
        async with httpx.AsyncClient(timeout=FETCH_TIMEOUT_S, follow_redirects=True) as client:
            resp = await client.get(document, headers={"Accept": ACCEPT})
    except httpx.HTTPError as exc:
        raise KGError(f"Cannot fetch {document}: {exc}") from exc
    if resp.status_code >= 400:
        raise KGError(f"{document} answered HTTP {resp.status_code}")
    content_type = resp.headers.get("content-type", "text/turtle").split(";")[0].strip()

    # 3. A property's reading: plain JSON, shown as the value it is.
    value = reading(resp.text, content_type)
    if value is not None:
        return {"url": url, "value": value[0], "content_type": content_type}

    # 4. RDF: parsed and laid out, the requested node first.
    graph = parse_graph(resp.text, document, content_type)
    return layout(graph, url, platform_root)


def reading(text: str, content_type: str):
    """(value,) when the body is plain JSON -- a property's reading -- and
    None when it is RDF (Turtle, or JSON-LD, which carries an @context).
    The value is wrapped so that a reading of null is still a reading."""
    if "json" not in content_type or "ld+json" in content_type:
        return None
    try:
        value = json.loads(text)
    except ValueError:
        return None
    if isinstance(value, dict) and "@context" in value:
        return None
    return (value,)


def parse_graph(text: str, base: str, content_type: str = "text/turtle") -> Graph:
    """`text` parsed as RDF; KGError when it is not."""
    rdf_format = "json-ld" if "json" in content_type else "turtle"
    graph = Graph()
    try:
        graph.parse(data=text, format=rdf_format, publicID=base)
    except Exception as exc:  # noqa: BLE001 - rdflib raises many kinds
        raise KGError(f"{base} is not parseable as {rdf_format}: {exc}") from exc
    return graph


# -- layout ---------------------------------------------------------------------


def layout(graph: Graph, focus: str, platform_root: str) -> Dict[str, Any]:
    """The graph's named subjects, each with its types and properties.

    Subjects are ordered with `focus` (the IRI asked for, or its document)
    first; blank nodes are not listed on their own but nested where they are
    used (for example a TD's forms), up to MAX_BNODE_DEPTH levels.
    """
    # 1. Named subjects, the focus first.
    subjects = sorted({s for s in graph.subjects() if isinstance(s, URIRef)}, key=str)
    focus_keys = {focus, focus.rstrip("/"), urldefrag(focus)[0], urldefrag(focus)[0].rstrip("/")}
    subjects.sort(key=lambda s: 0 if str(s) in focus_keys or
                  str(s).rstrip("/") in focus_keys else 1)

    # 2. Each subject with its properties.
    return {
        "url": focus,
        "triples": len(graph),
        "subjects": [_node(graph, s, platform_root, 0) for s in subjects],
    }


def _short(graph: Graph, term: URIRef) -> str:
    """A prefixed name for `term` when the graph knows a prefix, else the IRI."""
    try:
        return graph.namespace_manager.normalizeUri(term)
    except Exception:  # noqa: BLE001 - no prefix: the full IRI
        return str(term)


def _node(graph: Graph, subject, platform_root: str, depth: int) -> Dict[str, Any]:
    """One subject: IRI, types, and properties grouped by predicate."""
    types = [_short(graph, t) for t in graph.objects(subject, RDF.type)]
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for predicate, obj in sorted(graph.predicate_objects(subject), key=lambda po: str(po[0])):
        if predicate == RDF.type:
            continue
        grouped.setdefault(_short(graph, predicate), []).append(
            _object(graph, obj, platform_root, depth))
    return {
        "iri": str(subject) if isinstance(subject, URIRef) else None,
        "label": _label(str(subject)) if isinstance(subject, URIRef) else "(blank node)",
        "types": types,
        "properties": [{"predicate": p, "objects": objs} for p, objs in grouped.items()],
    }


def _object(graph: Graph, obj, platform_root: str, depth: int) -> Dict[str, Any]:
    """One object: an IRI (navigable when on the platform), a literal, or a
    nested blank node."""
    if isinstance(obj, URIRef):
        value = str(obj)
        return {"kind": "iri", "value": value, "label": _short(graph, obj)
                if _short(graph, obj) != value else _label(value),
                "navigable": same_origin(value, platform_root)}
    if isinstance(obj, Literal):
        datatype = _short(graph, obj.datatype) if obj.datatype else None
        return {"kind": "literal", "value": str(obj), "datatype": datatype,
                "lang": obj.language}
    if isinstance(obj, BNode) and depth < MAX_BNODE_DEPTH:
        return {"kind": "bnode", "node": _node(graph, obj, platform_root, depth + 1)}
    return {"kind": "bnode", "node": None}


def _label(iri: str) -> str:
    """The last path segment (and fragment) of an IRI, for a compact link."""
    document, fragment = urldefrag(iri)
    tail = document.rstrip("/").rsplit("/", 1)[-1] or document
    return f"{tail}#{fragment}" if fragment else tail
