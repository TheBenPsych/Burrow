"""Run ComfyUI's own workflow templates (v0.99.0).

The newest models (FastPAN2 long clips, TRELLIS.2 picture to 3D, Direct3D-V3 detail pass) come with official
workflows ("templates") that ship inside the picture engine. They are saved in the engine's page format (nodes with
widgets, links, sub-graphs, switches, notes). This module turns one into the format the engine runs (the "API"
format), the same way the engine's page does when you press Run:

- notes, reroutes and sub-graphs exist only on the page: notes are dropped, reroutes and sub-graphs are opened up,
- bypassed nodes pass their input straight through, muted ones are left out,
- each node's widget values are matched to its input names from the engine's own node list (/object_info), in the
  engine's order, skipping the extra "control after generate" value that seeds carry,
- switches fed by a fixed yes/no are settled, so the unused side (a model you don't have) never loads,
- only what the kept outputs need is run (previews and side steps are left out).

Callers then change the inputs they care about (picture, prompt, length, seed, file names) by node title or type,
and run it like any other workflow. Because the workflow comes from the engine itself, node names and settings always
match the engine that runs them. When a template isn't there (an older engine), callers say so instead of guessing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx

from . import comfy, config

PAGE_ONLY = {"Note", "MarkdownNote", "Reroute", "PrimitiveNode", "Label", "GroupNode"}
WIDGET_TYPES = {"INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"}
_disk_cache: dict[str, Path] = {}


class TemplateError(RuntimeError):
    pass


# ---------------- finding a template ----------------

def _template_dirs() -> list[Path]:
    """Folders where the engine's template packages keep their files."""
    roots = []
    py = Path(config.COMFY_PYTHON) if getattr(config, "COMFY_PYTHON", "") else None
    if py:
        roots.append(py.parent.parent)
    main = Path(config.COMFY_MAIN) if getattr(config, "COMFY_MAIN", "") else None
    if main:
        roots.append(main.parent)
    out = []
    for r in roots:
        for sp in [*r.glob("Lib/site-packages"), *r.glob("lib/python*/site-packages")]:
            out += [p for p in sp.glob("comfyui_workflow_templates*/**/templates") if p.is_dir()]
    return out


def find_on_disk(name: str) -> Path | None:
    if name in _disk_cache and _disk_cache[name].exists():
        return _disk_cache[name]
    for d in _template_dirs():
        p = d / name
        if p.is_file():
            _disk_cache[name] = p
            return p
    return None


async def load(name: str) -> dict[str, Any]:
    """A template by file name (e.g. "video_fastpan2.json"): from the running engine, else from its files."""
    if comfy.manager.running():
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.get(f"{comfy.manager.base_url}/templates/{name}")
            if r.status_code == 200 and r.content[:1] == b"{":
                return r.json()
        except (httpx.HTTPError, ValueError):
            pass
    p = find_on_disk(name)
    if p:
        return json.loads(p.read_text("utf-8"))
    raise TemplateError(f"The picture engine doesn't have the {name} workflow yet. Update Burrow's picture engine "
                        "(Settings → Updates) and try again.")


def has(name: str) -> bool:
    return find_on_disk(name) is not None


# ---------------- page format -> engine format ----------------

def _links_of(graph: dict[str, Any]) -> dict[int, tuple[Any, int, Any, int]]:
    """link id -> (from node, from slot, to node, to slot), from either link style."""
    out = {}
    for lk in graph.get("links") or []:
        if isinstance(lk, dict):
            out[int(lk["id"])] = (lk["origin_id"], int(lk["origin_slot"]), lk["target_id"], int(lk["target_slot"]))
        elif isinstance(lk, (list, tuple)) and len(lk) >= 5:
            out[int(lk[0])] = (lk[1], int(lk[2]), lk[3], int(lk[4]))
    return out


def _spec_order(info: dict[str, Any]) -> list[tuple[str, Any]]:
    inp = info.get("input") or {}
    order = info.get("input_order") or {}
    names: list[str] = []
    for part in ("required", "optional"):
        names += list(order.get(part) or (inp.get(part) or {}).keys())
    spec = {**(inp.get("required") or {}), **(inp.get("optional") or {})}
    return [(n, spec.get(n)) for n in names if n in spec]


DYNAMIC_COMBO = "COMFY_DYNAMICCOMBO_V3"  # a list whose pick adds its own widgets (named "<combo>.<widget>")


def _is_widget(spec: Any, sockets: set[str] | None = None, name: str = "") -> bool:
    """A value typed on the node (not a wire). v1.3.x: also the newer widget kinds (a colour picker, a 3D viewport,
    a list that adds widgets), which the engine marks socketless / widgetType, or which the page simply doesn't show
    as a socket. Missed, every value after them landed one place off (TRELLIS.2 on picture engine 0.49)."""
    if not isinstance(spec, (list, tuple)) or not spec:
        return False
    t, opts = spec[0], (spec[1] if len(spec) > 1 and isinstance(spec[1], dict) else {})
    if opts.get("forceInput") or opts.get("rawLink"):
        return False
    if isinstance(t, list) or t in WIDGET_TYPES or t == DYNAMIC_COMBO:
        return True
    if opts.get("socketless") or opts.get("widgetType"):
        return True
    return sockets is not None and bool(name) and name not in sockets


def _dynamic_options(spec: Any) -> dict[str, list[tuple[str, Any]]]:
    """A dynamic list's choices: {choice: [(widget name, spec), ...]} in the engine's order."""
    opts = spec[1] if isinstance(spec, (list, tuple)) and len(spec) > 1 and isinstance(spec[1], dict) else {}
    out: dict[str, list[tuple[str, Any]]] = {}
    for o in opts.get("options") or []:
        inp = o.get("inputs") or {}
        out[str(o.get("key"))] = [*(inp.get("required") or {}).items(), *(inp.get("optional") or {}).items()]
    return out


def _take_widgets(specs: list[tuple[str, Any]], values: list[Any], k: int, node: "_Node", prefix: str = "",
                  sockets: set[str] | None = None) -> int:
    """Put the page's widget values on the node's inputs in the engine's order; returns how many were used."""
    for name, spec in specs:
        if not _is_widget(spec, sockets, name):
            continue
        key = f"{prefix}{name}"
        val = values[k] if k < len(values) else None
        if k < len(values) and key not in node.inputs:
            node.inputs[key] = val
        k += 1
        if _has_control(name, spec) and k < len(values) and isinstance(values[k], str) \
                and values[k] in ("fixed", "increment", "decrement", "randomize"):
            k += 1
        if isinstance(spec, (list, tuple)) and spec and spec[0] == DYNAMIC_COMBO:
            picked = _dynamic_options(spec).get(str(val), [])
            k = _take_widgets(picked, values, k, node, f"{key}.")  # nested widgets are never sockets
    return k


def _has_control(name: str, spec: Any) -> bool:
    opts = spec[1] if isinstance(spec, (list, tuple)) and len(spec) > 1 and isinstance(spec[1], dict) else {}
    if "control_after_generate" in opts:
        return bool(opts["control_after_generate"])
    return name in ("seed", "noise_seed") and isinstance(spec, (list, tuple)) and spec[0] == "INT"


class _Node:
    def __init__(self, nid: str, cls: str, mode: int, title: str) -> None:
        self.id, self.cls, self.mode, self.title = nid, cls, mode, title
        self.inputs: dict[str, Any] = {}          # name -> value, or ("link", node id, slot)
        self.in_types: dict[str, str] = {}
        self.out_types: list[str] = []


def _flatten(graph: dict[str, Any], subgraphs: dict[str, dict[str, Any]], info: dict[str, Any], prefix: str,
             nodes: dict[str, _Node], ports: dict[str, Any], depth: int = 0) -> None:
    """Add the graph's nodes to `nodes` (ids prefixed for sub-graphs). `ports` maps a sub-graph instance's output
    slots to inner sources, and its input slots to outer sources, filled as we go."""
    if depth > 6:
        raise TemplateError("The workflow nests too deep.")
    links = _links_of(graph)
    for n in graph.get("nodes") or []:
        nid, cls = f"{prefix}{n['id']}", n.get("type", "")
        node = _Node(nid, cls, int(n.get("mode") or 0), n.get("title") or "")
        node.out_types = [o.get("type", "") for o in n.get("outputs") or []]
        if cls in subgraphs:
            sub = subgraphs[cls]
            # input slots of the instance -> what feeds them outside
            for slot, i in enumerate(n.get("inputs") or []):
                if i.get("link") is not None and int(i["link"]) in links:
                    o_from, o_slot, _t, _s = links[int(i["link"])]
                    ports[f"{nid}:in:{slot}"] = ("link", f"{prefix}{o_from}", o_slot)
            _flatten(sub, subgraphs, info, f"{nid}:", nodes, ports, depth + 1)
            inner_links = _links_of(sub)
            for slot, o in enumerate(sub.get("outputs") or []):
                for lid in o.get("linkIds") or []:
                    if int(lid) in inner_links:
                        f, fs, _t, _s = inner_links[int(lid)]
                        ports[f"{nid}:out:{slot}"] = ("link", f"{nid}:{f}", fs)
            node.cls = "__subgraph__"
            nodes[nid] = node
            continue
        node.in_types = {i.get("name", ""): i.get("type", "") for i in n.get("inputs") or []}
        for i in n.get("inputs") or []:
            if i.get("link") is None or int(i["link"]) not in links:
                continue
            f, fs, _t, _s = links[int(i["link"])]
            src = ("in", f"{prefix[:-1]}", fs) if int(f) == -10 else ("link", f"{prefix}{f}", fs)
            node.inputs[i.get("name", "")] = src
        nodes[nid] = node
        if cls in PAGE_ONLY or cls not in info:
            continue
        values = n.get("widgets_values")
        if isinstance(values, dict):
            for name, spec in _spec_order(info[cls]):
                if name in values and _is_widget(spec) and name not in node.inputs:
                    node.inputs[name] = values[name]
            for name, v in values.items():  # a dynamic list's own widgets ("sign_mode.fill")
                if "." in name and name not in node.inputs:
                    node.inputs[name] = v
            continue
        # the page's sockets (a widget turned into a socket keeps its value in the list: it still counts as a widget)
        # Only when the engine's own widget kinds don't account for every value (a kind Burrow doesn't know yet).
        values = list(values or [])
        before = dict(node.inputs)
        if _take_widgets(_spec_order(info[cls]), values, 0, node) != len(values) and "inputs" in n:
            sockets = {i.get("name", "") for i in n.get("inputs") or [] if not i.get("widget")}
            node.inputs = before
            _take_widgets(_spec_order(info[cls]), values, 0, node, sockets=sockets)


def _resolve(nodes: dict[str, _Node], ports: dict[str, Any], src: Any, seen: int = 0) -> Any:
    """Follow reroutes, sub-graph doors and bypassed nodes to the real source of a link (or None)."""
    if seen > 50 or not (isinstance(src, tuple) and src):
        return src
    kind, nid, slot = src
    if kind == "in":  # a sub-graph's own input slot
        return _resolve(nodes, ports, ports.get(f"{nid}:in:{slot}"), seen + 1)
    node = nodes.get(nid)
    if node is None:
        return None
    if node.cls == "__subgraph__":
        return _resolve(nodes, ports, ports.get(f"{nid}:out:{slot}"), seen + 1)
    if node.cls == "Reroute":
        return _resolve(nodes, ports, next(iter(node.inputs.values()), None), seen + 1)
    if node.mode == 4:  # bypassed: hand the first input of the same type through
        want = node.out_types[slot] if slot < len(node.out_types) else ""
        for name, v in node.inputs.items():
            if isinstance(v, tuple) and (node.in_types.get(name) == want or not want):
                return _resolve(nodes, ports, v, seen + 1)
        return None
    if node.mode == 2:
        return None
    return ("link", nid, slot)


def _constant(nodes: dict[str, _Node], ports: dict[str, Any], v: Any) -> Any:
    """The fixed value behind a link to a primitive node, or the value itself."""
    if not isinstance(v, tuple):
        return v
    r = _resolve(nodes, ports, v)
    if r and nodes.get(r[1]) and nodes[r[1]].cls.startswith("Primitive"):
        n = nodes[r[1]]
        if "value" in n.inputs and not isinstance(n.inputs["value"], tuple):
            return n.inputs["value"]
    return None


def to_api(ui: dict[str, Any], info: dict[str, Any], keep: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """The engine format of a page-format workflow. `keep`: class names of the outputs to run (default: every output
    node except previews)."""
    subgraphs = {s["id"]: s for s in ((ui.get("definitions") or {}).get("subgraphs") or [])}
    nodes: dict[str, _Node] = {}
    ports: dict[str, Any] = {}
    _flatten(ui, subgraphs, info, "", nodes, ports)
    real = {nid: n for nid, n in nodes.items() if n.cls in info and n.mode == 0}
    # settle switches fed by a fixed yes/no
    for n in real.values():
        if n.cls == "ComfySwitchNode":
            on = _constant(nodes, ports, n.inputs.get("switch"))
            if isinstance(on, bool):
                n.cls = "__switch__"
                n.inputs = {"value": n.inputs.get("on_true" if on else "on_false")}
    out: dict[str, dict[str, Any]] = {}
    for nid, n in real.items():
        ins: dict[str, Any] = {}
        for name, v in n.inputs.items():
            if isinstance(v, tuple):
                r = _resolve(nodes, ports, v)
                while r and nodes[r[1]].cls == "__switch__":
                    r = _resolve(nodes, ports, nodes[r[1]].inputs.get("value"))
                if r:
                    ins[name] = [r[1], r[2]]
            else:
                ins[name] = v
        if n.cls != "__switch__":
            out[nid] = {"class_type": n.cls, "inputs": ins, "_meta": {"title": n.title}}
    # keep only what the chosen outputs need
    outs = [nid for nid, n in out.items() if (info.get(n["class_type"]) or {}).get("output_node")
            and (n["class_type"] in keep if keep else not n["class_type"].startswith("Preview"))]
    if not outs:
        raise TemplateError("The workflow has nothing to save.")
    return prune(out, outs)


def prune(api: dict[str, dict[str, Any]], outputs: list[str]) -> dict[str, dict[str, Any]]:
    need, todo = set(), list(outputs)
    while todo:
        nid = todo.pop()
        if nid in need or nid not in api:
            continue
        need.add(nid)
        todo += [v[0] for v in api[nid]["inputs"].values() if isinstance(v, list) and len(v) == 2]
    return {k: v for k, v in api.items() if k in need}


# ---------------- changing a workflow ----------------

def find(api: dict[str, dict[str, Any]], cls: str = "", title: str = "") -> list[str]:
    """Node ids by class name and/or title (a regex, case ignored)."""
    return [nid for nid, n in api.items() if (not cls or n["class_type"] == cls)
            and (not title or re.search(title, (n.get("_meta") or {}).get("title", ""), re.I))]


def set_input(api: dict[str, dict[str, Any]], value: Any, name: str, cls: str = "", title: str = "") -> int:
    """Set an input on every matching node; returns how many changed."""
    hits = [nid for nid in find(api, cls, title) if cls or title]
    for nid in hits:
        api[nid]["inputs"][name] = value
    return len(hits)


def strip_meta(api: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {k: {"class_type": v["class_type"], "inputs": v["inputs"]} for k, v in api.items()}


def page_text(ui: dict[str, Any], title: str) -> str:
    """The text in a page node with this title (e.g. a policy or a fixed negative), from the page format itself."""
    def walk(g: dict[str, Any]) -> str:
        for n in g.get("nodes") or []:
            if re.search(title, n.get("title") or "", re.I):
                vals = n.get("widgets_values")
                if isinstance(vals, list) and vals and isinstance(vals[0], str):
                    return vals[0]
                if isinstance(vals, dict):
                    return next((v for v in vals.values() if isinstance(v, str)), "")
        return ""
    got = walk(ui)
    if got:
        return got
    for s in (ui.get("definitions") or {}).get("subgraphs") or []:
        got = walk(s)
        if got:
            return got
    return ""
