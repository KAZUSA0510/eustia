"""Insert canonical art into preserved slots or compose explicitly specified scenes."""
from collections import Counter
from copy import deepcopy
import math
import re
import unicodedata
import xml.etree.ElementTree as ET

from geometry import markers, style_for
from svgkit import (SVG, XL, add, canvas_box, fmt, guard, need, parse_svg, prefix, select,
                    set_look, sha, style_dict, tag, text_list, vals, view, xml)

DEFAULTS = dict(font_family="DejaVu Sans", font_size=20, font_weight=500, text_color="#142F42",
                background="#FFFFFF", line_color="#42647A", line_width=2, icon_size=92,
                margin=26, gap=44, label_gap=12, leading=1.25, palette={},
                line_cap="round", line_join="round", arrow_scale=4.8)


def resolve(st, value):
    if isinstance(value, str) and value.startswith("$"):
        return st["palette"][value[1:]]
    return value


def approx_width(label, size):
    def units(c):
        if unicodedata.east_asian_width(c) in "WF":
            return 1
        if unicodedata.combining(c):
            return 0
        if c in "Il i.,′:|!":
            return .3
        return .88 if c in "WmMw@%" else .6
    return size * sum(map(units, label))


def bounds(box):
    need(len(box) == 4 and all(math.isfinite(n) for n in box) and min(box[2:]) > 0,
         f"invalid box [x,y,w,h]: {box}")
    return list(box)


def mid(b):
    return b[0]+b[2]/2, b[1]+b[3]/2


def write_text(root, item, st, warnings, area, available=None):
    label = item["text"]
    need(isinstance(label, str), "labels must be strings, including numeric labels")
    if not label:
        return
    x, y = item["xy"]
    size = item.get("size", st["font_size"])
    anchor = item.get("anchor", st.get("text_anchor","middle"))
    factor = {"middle": .5, "start": 0, "end": 1}[anchor]
    leading = st["leading"] * size
    text = add(root, "text", x=x, y=y, text_anchor=anchor, fill=resolve(st, item.get("color", st["text_color"])),
               font_family=item.get("font", st["font_family"]), font_size=size,
               font_weight=item.get("weight", st["font_weight"]), id=item.get("text_id"))
    text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    lines = label.split("\n")
    if len(lines) == 1:
        text.text = label
    else:
        for i, line in enumerate(lines):
            add(text, "tspan", x=x, y=y+i*leading).text = line
    width = max(approx_width(line, size) for line in lines)
    if ((available and width > available) or x-factor*width < area[0] or x+(1-factor)*width > area[0]+area[2]
            or y-size < area[1] or y+(len(lines)-1)*leading+size*.25 > area[1]+area[3]):
        warnings.append(f"inspect label fit at {x:.1f},{y:.1f}: {label[:80]}")


def slot_box(slot):
    if tag(slot) in ("image", "rect", "use", "svg"):
        def val(name):
            return float(re.sub(r"px$", "", slot.get(name, "0")))
        return bounds([val(k) for k in ("x", "y", "width", "height")])
    if tag(slot) == "circle":
        x, y, r = (float(slot.get(k, "0")) for k in ("cx", "cy", "r"))
        return bounds([x-r, y-r, 2*r, 2*r])
    raise ValueError("supply a local box for slot " + slot.get("id", ""))


def inside(inner, outer):
    x, y, w, h = inner
    l, t, width, height = outer
    return x >= l-1e-5 and y >= t-1e-5 and x+w <= l+width+1e-5 and y+h <= t+height+1e-5


def prepare_source(root, rules, warnings, style):
    has_css = any(tag(e) == "style" for e in root.iter())
    for rule in rules:
        targets = select(root, rule["select"])
        need(targets and len(targets) == rule.get("count", len(targets)),
             f"rule {rule['select']} matched {len(targets)}")
        for e in targets:
            set_look(e, {k:resolve(style, v) for k, v in rule["set"].items()}, has_css)
    if has_css:
        warnings.append("check inherited CSS, !important, class and tag selectors in rendered SVG")


def exact(root, element_id):
    matches = select(root, "#" + element_id)
    need(len(matches) == 1, f"expected exactly one #{element_id}")
    return matches[0]


def source_edges(root, refs, node_ids):
    records = []
    parents = {e:p for p in root.iter() for e in p}
    for ref in refs:
        need(ref["from"] in node_ids and ref["to"] in node_ids, "unknown source_nodes in source_edges")
        targets = select(root, ref["select"])
        need(len(targets) == 1 or "index" in ref, "give unique edge selector or zero-based index")
        el = targets[ref.get("index", 0)]
        attrs = dict(el.attrib)
        inherited = style_for(el, parents)
        attrs.update({k:inherited[k] for k in ("stroke","stroke-width","stroke-dasharray","marker-start",
                                              "marker-end","stroke-linecap","stroke-linejoin") if k in inherited})
        observed = markers(inherited)
        record = {k:attrs[k] for k in ("id","d","points","x1","x2","y1","y2","stroke","stroke-width",
                  "stroke-linecap","stroke-linejoin","stroke-dasharray","marker-start","marker-end","transform") if k in attrs}
        record.update({k:ref[k] for k in ("select","from","to","index","arrow") if k in ref})
        record.setdefault("arrow", observed)
        need(record["arrow"] in {"start","end","both","none"}, "invalid arrow for "+ref["select"])
        records.append(record)
    return records


class Figure:
    def __init__(self, f, style, stages, bank, mode, base):
        self.f, self.st, self.stages, self.bank, self.mode = f, style, stages, bank, mode
        self.log, self.warnings, self.used, self.boxes, self.edges = [], [], {}, {}, []
        self.connectors, self.protected = [], {}
        self.direction = f.get("direction", "free" if f.get("source") else "LR")
        self.original = None
        if f.get("source"):
            self.original = (base / f["source"]).read_bytes()
            self.root = parse_svg(self.original, check=False)
            self.before = text_list(self.root)
            self.protected = {i:sha(xml(exact(self.root, i))) for i in f.get("protect", [])}
            prepare_source(self.root, style.get("rules", []) + f.get("rules", []), self.warnings, style)
        else:
            w, h = f["size"]
            self.root = add(None, "svg", width=w, height=h, viewBox=vals([0, 0, w, h]))
            bg = resolve(style, style["background"])
            if bg and bg != "none":
                add(self.root, "rect", x=0, y=0, width=w, height=h, fill=bg)
        self.area = view(self.root)
        self.pre = "series-"
        ids = [e.get("id", "") for e in self.root.iter()]
        while any(i.startswith(self.pre) for i in ids):
            self.pre = "_" + self.pre
        self.defs = add(None, "defs")
        self.links = add(None, "g", id=self.pre+"links")
        self.markers = {}

    def place(self, parent, key, box):
        meta, src = self.bank[key]
        vb = bounds(meta["viewBox"])
        x, y, w, h = bounds(box)
        scale = min(w/vb[2], h/vb[3])
        tx = x+(w-vb[2]*scale)/2 - vb[0]*scale
        ty = y+(h-vb[3]*scale)/2 - vb[1]*scale
        frame = add(parent, "g", data_asset_id=key, data_source=meta.get("file", key),
                    data_sha256=meta["sha256"],
                    transform=f"translate({fmt(tx)} {fmt(ty)}) scale({fmt(scale)})")
        ident = self.pre+"art-"+str(len(self.used)+1)
        if self.mode == "use":
            if key not in self.used:
                cloned = deepcopy(src)
                prefix(cloned, ident + "-")
                add(self.defs, "g", id=ident).append(cloned)
                self.used[key] = ident
            add(frame, "use").set("{%s}href" % XL, "#" + self.used[key])
        else:
            cloned = deepcopy(src)
            prefix(cloned, ident + "-")
            frame.append(cloned)
            self.used[ident] = key

    def assets(self, node, stage, holder, box):
        keys = stage["assets"] if "assets" in stage else [stage["asset"]]
        need(isinstance(keys, list), "assets must be a list")
        if "boxes" in node:
            boxes = node["boxes"]
        elif keys:
            x, y, w, h = box
            boxes = [[x + i*w/len(keys), y, w/len(keys), h] for i in range(len(keys))]
        else:
            boxes = []
        need(len(boxes) == len(keys), "supply exactly one box per occurrence")
        for key, area in zip(keys, boxes):
            need(inside(bounds(area), box), f"asset {key} is outside node {node['id']}")
            self.place(holder, key, area)
        absolute = canvas_box(self.root, holder, box) if self.original else box
        if absolute is None:
            self.warnings.append(f"check nested SVG or CSS coordinates of {node['id']} manually")
        else:
            need(inside(absolute, self.area), f"node {node['id']} outside viewBox")
        self.log.append(dict(id=node["id"], stage=node["stage"], assets=keys, box=box, boxes=boxes,
                             svg_id=holder.get("id"), canvas_box=absolute))

    def patch(self, node, stage):
        selector = "#" + node["slot"]
        slot = exact(self.root, node["slot"])
        need(slot is not self.root and tag(slot) not in {"defs", "symbol", "text", "tspan"},
             "choose only the icon slot, never a complete node or definition")
        need(not text_list(slot) or node.get("replace_icon_text") is True,
             f"{selector} contains text, narrow the target")
        box = bounds(node["box"]) if "box" in node else slot_box(slot)
        keep = {"id", "transform", "clip-path", "mask", "opacity", "aria-label", "role"}
        keep.update(node.get("keep", []))
        if "transform" in slot.get("style", ""):
            raise ValueError("move CSS transforms to local SVG transform before replacing " + selector)
        keepers = {k: v for k, v in slot.attrib.items() if k in keep}
        tail = slot.tail
        slot.clear()
        slot.tag, slot.tail = "{%s}g" % SVG, tail
        slot.attrib.update(keepers)
        slot.set("data-stage", node["stage"])
        slot.set("data-node-id", str(node["id"]))
        self.assets(node, stage, slot, box)
        self.log[-1]["slot"] = node["slot"]
        if "label_ref" in node:
            ref = node["label_ref"]
            target = (exact(self.root, ref) if isinstance(ref, str) else
                      [e for e in self.root.iter() if tag(e) == "text"][ref])
            need(tag(target) == "text", "label_ref must identify a text element")
            label = "".join(target.itertext())
            need(label == node.get("label", label), f"wrong source label {label!r}")
            self.log[-1].update(label=label, label_ref=ref)
            try:
                point = canvas_box(self.root, target, [float(target.get(k, "0")) for k in ("x","y")] + [0,0])
                if point is not None:
                    self.log[-1]["label_xy"] = point[:2]
            except ValueError:
                self.warnings.append("check complex text positions on " + selector)
        self.boxes[node["id"]] = box

    def compose(self, node, stage, i, count):
        s, area = self.st, self.area
        w, h = area[2:]
        m, gap, size = s["margin"], s["gap"], s["font_size"]
        direction = self.direction
        title = node.get("label", stage.get("label", ""))
        need(isinstance(title, str), "labels must be strings")
        size = node.get("label_style", {}).get("size", size)
        nlines = (title.count("\n")+1) if title else 0
        below = self.caption_space
        avail = node.get("label_width")
        if "box" in node:
            box = bounds(node["box"])
        else:
            need(direction in ("LR", "RL", "TB", "BT"), "supply boxes for non-linear layouts")
            horiz = direction in ("LR", "RL")
            j = count-i-1 if direction in ("RL", "BT") else i
            cw = (w-2*m)/count if horiz else w-2*m
            ch = h-2*m if horiz else (h-2*m)/count
            side = min(s["icon_size"], cw-(gap if horiz and count > 1 else 0), ch-below-(gap if not horiz and count > 1 else 0))
            need(side > 0, f"no room for node {node['id']}, adjust layout or supply box")
            x = m+cw*(j+.5) if horiz else w/2
            y = h/2 if horiz else m+ch*(j+.5)
            box = [x-side/2, y-(side+below)/2, side, side]
            avail = avail or cw-6
        x, y, bw, bh = box
        need(x >= -1e-6 and y >= -1e-6 and x+bw <= w+1e-6 and y+bh <= h+1e-6,
             f"node {node['id']} outside canvas")
        holder = add(self.root, "g", id=node.get("svg_id", self.pre+"node-"+str(i+1)),
                     data_node_id=node["id"], data_stage=node["stage"])
        self.assets(node, stage, holder, box)
        xy = node.get("label_xy", [x+bw/2, y+bh+s["label_gap"]+size])
        label = {"text": title, "xy": xy, "color": stage.get("color", s["text_color"])}
        label.update(node.get("label_style", {}))
        write_text(holder, label, s, self.warnings, area, avail)
        self.log[-1].update(label=title, label_xy=xy, label_style=node.get("label_style", {}))
        bottom = xy[1] + (nlines-1)*size*s["leading"] + size*.28 if title else y+bh
        self.boxes[node["id"]] = box + [max(0,bottom-y-bh)]

    def link(self, edge):
        if isinstance(edge, list):
            need(len(edge) == 2, "edge must contain source and target")
            edge = {"from": edge[0], "to": edge[1]}
        a, b = edge["from"], edge["to"]
        need(a in self.boxes and b in self.boxes, f"unknown edge endpoint {a} -> {b}")
        box1, box2 = self.boxes[a], self.boxes[b]
        self.edges.append([a, b])
        s = self.st
        color = resolve(s, edge.get("color", s["line_color"]))
        sw = edge.get("width", s["line_width"])
        arrow = edge.get("arrow", s.get("arrow", "end"))
        tip_color = resolve(s, edge.get("arrow_color", s.get("arrow_color", color)))
        need(arrow in ("start", "end", "both", "none"), f"invalid arrow {arrow}")
        if edge.get("d"):
            d = edge["d"]
        else:
            x1, y1 = mid(box1)
            x2, y2 = mid(box2)
            dx, dy = x2-x1, y2-y1
            pad = max(sw*3.0, 5)
            if abs(dy) < .001 and dx:
                sign = 1 if dx > 0 else -1
                x1 += sign*(box1[2]/2+pad)
                x2 -= sign*(box2[2]/2+pad)
            elif abs(dx) < .001 and dy:
                sign = 1 if dy > 0 else -1
                y1 += sign*(box1[3]/2+pad) + (box1[4] if sign == 1 else 0)
                y2 -= sign*(box2[3]/2+pad)
                if sign == -1:
                    y2 += box2[4]
            else:
                raise ValueError(f"give an explicit SVG path d for diagonal, loop or staggered link {a} -> {b}")
            need(dx*(x2-x1)+dy*(y2-y1) > 0 and math.hypot(x2-x1, y2-y1) > sw*5,
                 f"insufficient arrow space {a} -> {b}")
            d = "M " + vals((x1,y1)) + " L " + vals((x2,y2))
        self.connectors.append(dict(edge, d=d, color=color, width=sw, arrow=arrow, arrow_color=tip_color))
        line = add(self.links, "path", d=d, data_from=a, data_to=b, id=edge.get("id"),
                   fill="none", stroke=color, stroke_width=sw, stroke_linecap=s["line_cap"],
                   stroke_linejoin=s["line_join"], stroke_dasharray=edge.get("dash"))
        for end in ("start", "end"):
            if arrow not in (end, "both"):
                continue
            key = tip_color, sw, end
            if key not in self.markers:
                ident = self.pre+"arrow-"+str(len(self.markers)+1)
                self.markers[key] = ident
                start = end == "start"
                m = add(self.defs, "marker", id=ident, markerWidth=sw*s["arrow_scale"], markerHeight=sw*s["arrow_scale"],
                        viewBox="0 0 10 10", refX=4 if start else 6, refY=5, orient="auto", markerUnits="userSpaceOnUse")
                add(m, "path", d="M9 1 L1 5 L9 9 Z" if start else "M1 1 L9 5 L1 9 Z", fill=tip_color, stroke="none")
            line.set("marker-" + end, "url(#" + self.markers[key] + ")")

    def build(self):
        f = self.f
        nodes = f["nodes"]
        need(nodes or self.original, "no nodes")
        self.caption_space = 0
        if self.original:
            slot_ids = {n["slot"] for n in nodes}
            need(len(slot_ids) == len(nodes), "do not replace one slot twice")
            for el in self.root.iter():
                if el.get("id") in slot_ids or tag(el) in {"defs","symbol","mask","clipPath","marker","pattern"}:
                    need(not any(sub is not el and sub.get("id") in slot_ids for sub in el.iter()),
                         "overlapping slots or slot inside a definition")
        else:
            for n in nodes:
                label = n.get("label", self.stages[n["stage"]].get("label",""))
                if label and "box" not in n:
                    size = n.get("label_style",{}).get("size", self.st["font_size"])
                    self.caption_space = max(self.caption_space, self.st["label_gap"] +
                                             size * (label.count("\n")+1) * self.st["leading"])
        for i, n in enumerate(nodes):
            need(str(n["id"]).strip() and n["id"] not in self.boxes, "missing/duplicate node id")
            stage = self.stages[n["stage"]]
            if self.original:
                self.patch(n, stage)
            else:
                self.compose(n, stage, i, len(nodes))
        if self.original:
            need(not (f.get("edges") or f.get("chain") or f.get("texts")), "patch mode retains existing text and edges")
            for key, digest in self.protected.items():
                need(sha(xml(exact(self.root, key))) == digest, f"protected source element {key} changed")
            self.connectors = source_edges(self.root, f.get("source_edges", []), self.boxes)
            self.edges = [[e["from"],e["to"]] for e in self.connectors]
            if not any(n.get("replace_icon_text") for n in nodes):
                need(text_list(self.root) == self.before, "patch changed source text; check slot or asset text")
        else:
            need(not (f.get("chain") and "edges" in f), "choose chain OR edges")
            edges = ([[a["id"], b["id"]] for a, b in zip(nodes, nodes[1:])] if f.get("chain") else f.get("edges", []))
            for edge in edges:
                self.link(edge)
            if len(self.links):
                self.root.insert(1 if len(self.root) and tag(self.root[0]) == "rect" else 0, self.links)
            for item in f.get("texts", []):
                write_text(self.root, item, self.st, self.warnings, self.area)
        if len(self.defs):
            self.root.insert(0, self.defs)
        guard(self.root)
        if self.direction in ("LR","RL","TB","BT") and all(n["canvas_box"] for n in self.log):
            axis = 0 if self.direction in ("LR","RL") else 1
            sign = 1 if self.direction in ("LR","TB") else -1
            positions = [mid(n["canvas_box"])[axis]*sign for n in self.log]
            need(all(a < b for a,b in zip(positions,positions[1:])),
                 f"node positions contradict {self.direction}; use flow order or 'free' for branches")
        need(len({str(n["id"]) for n in self.log}) == len(nodes), "duplicate serialized node ids")
        info = {"direction": self.direction, "viewBox": self.area,
                "node_count": len(nodes), "stages": [n["stage"] for n in nodes],
                "node_assets": {str(n["id"]):n["assets"] for n in self.log},
                "asset_counts": dict(Counter(k for row in self.log for k in row["assets"])),
                "labels": text_list(self.root), "nodes": self.log,
                "node_labels": {str(n["id"]):n["label"] for n in self.log if "label" in n}}
        if not self.original or "source_edges" in f:
            info.update(edges=self.edges, connectors=self.connectors, arrows=[c["arrow"] for c in self.connectors])
        if self.original:
            info.update(source=f["source"], source_sha256=sha(self.original), rules=f.get("rules", []),
                        protected=self.protected)
        for field, expected in f.get("expect", {}).items():
            need(field in info and info[field] == expected,
                 f"expected {field}={expected}, got {info.get(field)}")
        raw = xml(self.root)
        parse_svg(raw)
        return raw, info, self.warnings
