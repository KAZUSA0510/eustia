"""Read the serialized connectors in root coordinates. Never infer flow from left/right alone."""
import math
import re
from svgkit import canvas_box, need, select, style_dict, tag

NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
ARGS = {"M":2, "L":2, "H":1, "V":1, "C":6, "S":4, "Q":4, "T":2, "A":7}


def path_points(el):
    """Ordered endpoints, including shorthand and repeated arguments, for a single open subpath."""
    kind = tag(el)
    if kind == "line":
        return [tuple(float(el.get(k+i, "0")) for k in "xy") for i in "12"]
    if kind == "polyline":
        nums = list(map(float, re.findall(NUMBER, el.get("points",""))))
        need(len(nums) % 2 == 0, "malformed polyline")
        return list(zip(nums[::2], nums[1::2]))
    if kind != "path":
        return []
    d = el.get("d","")
    tokens = re.findall(NUMBER + "|[a-zA-Z]", d)
    if re.sub(NUMBER + "|[a-zA-Z]", "", d).strip(" ,\n\r\t"):
        return []
    pts = []
    i, command, x, y = 0, "", 0, 0
    while i < len(tokens):
        if tokens[i].isalpha():
            command = tokens[i]
            i += 1
        cmd = command.upper()
        if cmd not in ARGS or (cmd == "M" and pts) or (not pts and cmd != "M"):
            return []  # closed, multiple, hand-drawn or ambiguous
        n = ARGS[cmd]
        args = tokens[i:i+n]
        if len(args) < n or any(t.isalpha() for t in args):
            return []
        values = list(map(float, args))
        i += n
        dx, dy = (x, y) if command.islower() else (0, 0)
        if cmd == "H":
            x = dx + values[0]
        elif cmd == "V":
            y = dy + values[0]
        else:
            x, y = dx + values[-2], dy + values[-1]
        if cmd == "M":
            command = "l" if command == "m" else "L"
        pts.append((x, y))
    return pts


def style_for(el, parents):
    values = {}
    while el is not None:
        for key, value in {**el.attrib, **style_dict(el.get("style", ""))}.items():
            if value.strip() != "inherit":
                values.setdefault(key, value)
        el = parents.get(el)
    return values


def markers(attrs):
    start, end = [attrs.get("marker-"+k, attrs.get("marker", "none")).strip() != "none"
                  for k in ("start", "end")]
    return "both" if start and end else "start" if start else "end" if end else "none"


def distance(p, rect):
    l, t, w, h = rect
    x, y = p
    return math.hypot(max(l-x, 0, x-l-w), max(t-y, 0, y-t-h))


def check_edges(root, info, warnings):
    parents = {e:p for p in root.iter() for e in p}
    boxes = {n["id"]:n["canvas_box"] for n in info["nodes"]}
    if info["direction"] in ("TB","BT"):
        # Arrow clearance includes a centred caption immediately below its icon.
        for node in info["nodes"]:
            box, xy = node["canvas_box"], node.get("label_xy")
            if box and xy and box[0] <= xy[0] <= box[0]+box[2] and box[1]+box[3] <= xy[1] < box[1]+2*box[3]:
                boxes[node["id"]] = [*box[:3], xy[1]-box[1]]
    drawn = [e for e in root.iter() if e.get("data-from") is not None and e.get("data-to") is not None]
    patch = "source" in info
    records = info.get("connectors", [])
    if not patch:
        need(len(drawn) == len(records), "unexpected number of drawn connectors")
    checked = []
    for i, ref in enumerate(records):
        a, b = ref["from"], ref["to"]
        name = f"edge {a} -> {b}"
        el = select(root, ref["select"])[ref.get("index",0)] if patch else drawn[i]
        attrs = style_for(el, parents)
        mark = markers(attrs)
        arrow = ref["arrow"]
        if mark != "none" or not patch:
            need(mark == arrow, f"{name}: actual marker {mark} differs from {arrow}")
        elif arrow != "none":
            warnings.append(f"{name}: inspect hand-drawn arrow or stylesheet marker ({arrow})")
        if arrow == "both":
            warnings.append(f"{name}: verify both arrowheads and intended two-way relation")
        if tag(el) in ("line","polyline","path"):
            pts = path_points(el)
        else:
            pts = []
        row = {"edge":[a,b], "markers":mark}
        checked.append(row)
        if len(pts)<2 or a==b or pts[0]==pts[-1]:
            warnings.append(f"{name}: inspect loop, multi-part or nonstandard path and tips")
            continue
        ends = [canvas_box(root, el, [*p,0,0]) for p in (pts[0],pts[-1])]
        if None in ends or not boxes[a] or not boxes[b]:
            warnings.append(f"{name}: inspect nested/CSS transforms in the final preview")
            continue
        start, end = [q[:2] for q in ends]
        need(all(math.isfinite(x) for x in start+end), f"{name}: nonfinite geometry")
        row.update(start=start,end=end)
        ab = distance(start,boxes[a]) + distance(end,boxes[b])
        ba = distance(start,boxes[b]) + distance(end,boxes[a])
        tol = 1e-5 * max(info["viewBox"][2:])
        if mark == "none" and patch and arrow in ("start","end") and ab > ba+tol:
            warnings.append(f"{name}: path runs from target to source, inspect drawn arrowhead")
        if arrow in ("end", "start") and mark != "none":
            need(ab <= ba+tol,
                 f"{name}: reversed path {start} -> {end}, marker-{mark} points to the wrong node")
        if arrow in ("both", "none") and ab > ba:
            start, end = end, start
        for point, target in ((start,a),(end,b)):
            nearest = min((k for k in boxes if boxes[k]), key=lambda k: distance(point,boxes[k]))
            gap = distance(point, boxes[target])
            alt = distance(point, boxes[nearest])
            if arrow in ("start","end") and mark != "none" and nearest not in (a,b) and alt <= tol:
                need(gap <= tol, f"{name}: endpoint {point} is in unrelated node {nearest}, expected {target}")
            if abs(ab-ba) <= tol or alt+tol < gap or gap > max(boxes[target][2:])*1.25:
                warnings.append(f"{name}: check endpoint {point} for {target}, nearest node {nearest}")
    return checked
