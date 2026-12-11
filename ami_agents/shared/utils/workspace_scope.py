"""Where a device is: its workspace, reached by room class or by group name.

An artifact is contained by its workspace and by nothing else
(`?workspace hmas:contains ?artifact`). A goal or predicate says which
workspace in one of two ways, never both:

- a room, by its class (`location_class`, `homeont:Garage`): the workspace's
  `homeont:hasSpace` is of that class;
- a device group, by its name (`device_group`, "Invertoare"): the workspace's
  `homeont:hasGroup` has that label. A group is named, not classed, because
  `homeont:DeviceGroup` has no subclasses: its class could never say which
  group.

Every query that scopes a device by place builds its pattern here, and every
graph walk that reports a device's place uses `workspace_place`, so a room and
a group are reached the same way everywhere.

Example: "there is solar", read on the inverter in the Invertoare group, is
looked up with

    ?workspace hmas:contains ?artifact .
    ?workspace homeont:hasSpace|homeont:hasGroup ?place .
    ?place rdfs:label "Invertoare" .

and `workspace_place(graph, <solarassistant_effekta>)` answers
`(None, "Invertoare")`.
"""

from __future__ import annotations

from typing import Any, Optional, Tuple

from rdflib import Graph, URIRef
from rdflib.namespace import RDF, RDFS

from .namespaces import HMAS, HOMEONT, in_namespace, shorten
from .vocabulary import vocabulary


# -- the SPARQL pattern ----------------------------------------------------------

def workspace_scope(artifact: str, workspace: str, location: Optional[str] = None,
                    group: Optional[str] = None) -> str:
    """The SPARQL block placing `artifact` in a workspace of the given room
    class or device group.

    Every argument is a SPARQL term: a variable (`?locationClass`) that the
    caller binds, or a CURIE or literal that the caller has written out. The
    path is the same for a room and a group; only the last test differs -- a
    room by class, a group by name. With neither, the block only ties the
    artifact to its workspace.

    Raises ValueError when given both: a query requiring a room *and* a group
    matches nothing, since a workspace has one or the other.
    """
    # 1. Never both: that would be a query that silently matches nothing.
    if location and group:
        raise ValueError("a device is placed by room class or by group name, not both")

    # 2. The containment, then the workspace's place, then the one test.
    lines = [f"{workspace} hmas:contains {artifact} ."]
    if location or group:
        lines.append(f"{workspace} homeont:hasSpace|homeont:hasGroup ?place .")
        lines.append(f"?place a {location} ." if location
                     else f"?place rdfs:label {group} .")
    return " ".join(lines)


# -- the same walk over the graph ----------------------------------------------------------

def place_of_workspace(graph: Graph, workspace: Any) -> Tuple[Optional[str], Optional[str]]:
    """`(location_class, device_group)` of a workspace; at most one is set.

    The room class is the most specific homeont class of the workspace's
    space, without the generic `homeont:BuildingSpace`; the group is the label
    of its device group. `(None, None)` for a workspace that is neither.
    """
    # 1. A room: its most specific class.
    for space in sorted(graph.objects(workspace, HOMEONT.hasSpace), key=str):
        classes = _most_specific(graph.objects(space, RDF.type))
        classes = [c for c in classes if c != shorten(HOMEONT.BuildingSpace)]
        if classes:
            return classes[0], None

    # 2. A device group: its name.
    for group in sorted(graph.objects(workspace, HOMEONT.hasGroup), key=str):
        label = graph.value(group, RDFS.label)
        if label is not None:
            return None, str(label)
    return None, None


def workspace_place(graph: Graph, artifact: Any) -> Tuple[Optional[str], Optional[str]]:
    """`(location_class, device_group)` of the workspace containing `artifact`.

    The Python twin of `workspace_scope`: from the artifact to its workspace
    (`hmas:contains`), then to its room or its group.
    """
    for workspace in sorted(graph.subjects(HMAS.contains, URIRef(str(artifact))), key=str):
        place = place_of_workspace(graph, workspace)
        if place != (None, None):
            return place
    return None, None


def _most_specific(classes) -> list:
    """The homeont classes no other class in the set specialises, as CURIEs.

    A graph closed under subclass inference gives a space its ancestors as
    types too; only the most specific say which room it is.
    """
    vocab = vocabulary()
    classes = {c for c in classes if isinstance(c, URIRef) and in_namespace(c, HOMEONT)}
    ancestors = set()
    for cls in classes:
        ancestors |= set(vocab.transitive_objects(cls, RDFS.subClassOf)) - {cls}
    return [shorten(c) for c in sorted(classes - ancestors, key=str)]
