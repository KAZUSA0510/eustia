"""Small self-contained SVG primitives. Standard library only."""
import base64
import hashlib
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

SVG = "http://www.w3.org/2000/svg"
XL = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG)
ET.register_namespace("xlink", XL)
URL = re.compile(r"""url\(\s*['"]?#([^"')\s]+)['"]?\s*\)""", re.I)
PAINT = {"fill", "stroke", "color", "stop-color", "flood-color", "lighting-color"}
LOOK = PAINT | {"stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray",
                "font-family", "font-size", "font-weight", "font-style", "letter-spacing",
                "rx", "ry", "fill-opacity", "stroke-opacity", "opacity"}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_json(path):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            need(k not in result, "duplicate JSON key: " + k)
            result[k] = v
        return result
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    json.dumps(data, allow_nan=False)
    return data


def js(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def outpath(folder, name):
    need(isinstance(name, str) and name.strip(), "missing filename")
    folder = Path(folder).resolve()
    rel = Path(name)
    need(not rel.is_absolute() and ".." not in rel.parts, f"use a relative output path: {name}")
    dest = (folder / rel).resolve()
    need(folder in dest.parents, f"path escapes output: {name}")
    return dest


def fmt(x):
    if isinstance(x, (float, int)):
        need(math.isfinite(x), "nonfinite coordinate")
        return ("%.6f" % x).rstrip("0").rstrip(".") if x else "0"
    return str(x)


def vals(numbers):
    return " ".join(map(fmt, numbers))


def tag(el):
    return el.tag.rsplit("}", 1)[-1]


def add(parent, kind, **attr):
    el = ET.SubElement(parent, "{%s}%s" % (SVG, kind)) if parent is not None else ET.Element("{%s}%s" % (SVG, kind))
    for key, value in attr.items():
        if value is not None:
            el.set(key.replace("_", "-"), fmt(value))
    return el


def xml(root):
    # Indentation can add visible spaces between tspans.
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def parse_svg(raw, check=True):
    if isinstance(raw, str):
        raw = raw.encode()
    need(not re.search(br"<!ENTITY|<!DOCTYPE[^>]*\[|<\?xml-stylesheet", raw, re.I),
         "remove external XML declarations or entities")
    root = ET.fromstring(raw)
    need(tag(root) == "svg", "not an SVG document")
    for e in root.iter():
        if isinstance(e.tag, str) and "}" not in e.tag:
            e.tag = "{%s}%s" % (SVG, e.tag)
    if check:
        guard(root)
    return root


def guard(root):
    ids, refs = set(), set()
    for e in root.iter():
        t = tag(e).lower()
        need(t not in {"script", "foreignobject", "iframe", "animate", "animatetransform", "set"},
             f"convert dynamic/HTML element {t} to static SVG first")
        ident = e.get("id")
        if ident is not None:
            need(ident and ident not in ids, f"missing or duplicate SVG id: {ident}")
            ids.add(ident)
        entries = list(e.attrib.items())
        if t == "style":
            entries.append(("css", e.text or ""))
        for key, value in entries:
            name = key.split("}")[-1].lower()
            need(not name.startswith("on"), "event handlers are not supported")
            if name in ("href", "src"):
                if value.startswith("#"):
                    refs.add(value[1:])
                else:
                    need(t == "image" and value.lower().startswith(("data:image/png;base64,", "data:image/jpeg;base64,")),
                         "embed a local bitmap or inline vector first, found external reference: " + value[:60])
            if "url(" in value.lower() or name in ("style", "css"):
                refs.update(URL.findall(value))
                need(not re.search(r"url\s*\(|@import", URL.sub("", value), re.I),
                     "external or unsupported CSS URL")
    need(not (refs - ids), "unresolved SVG references: " + str(sorted(refs - ids)[:10]))
    return ids


def view(root):
    if root.get("viewBox"):
        v = [float(a) for a in re.split(r"[\s,]+", root.get("viewBox").strip())]
    else:
        def px(key):
            m = re.fullmatch(r"\s*([0-9.]+)(px|pt|cm|mm|in)?\s*", root.get(key, ""))
            need(m, "need viewBox or absolute width/height")
            return float(m[1]) * {None: 1, "px": 1, "pt": 96/72, "in": 96, "mm": 96/25.4, "cm": 96/2.54}[m[2]]
        v = [0, 0, px("width"), px("height")]
    need(len(v) == 4 and v[2] > 0 and v[3] > 0 and all(map(math.isfinite, v)), "bad viewBox")
    return v


def text_list(root):
    def walk(node):
        if tag(node) in {"defs", "symbol", "clipPath", "mask", "marker", "pattern"}:
            return
        if tag(node) == "text":
            yield "".join(node.itertext())
        else:
            for child in node:
                yield from walk(child)
    return list(walk(root))


def prefix(root, pre):
    names = {e.get("id"): pre + e.get("id") for e in root.iter() if e.get("id")}
    for e in root.iter():
        if e.get("id"):
            e.set("id", names[e.get("id")])
        for k, val in list(e.attrib.items()):
            if k.split("}")[-1] == "href" and val.startswith("#"):
                val = "#" + names[val[1:]]
            if k in ("aria-labelledby", "aria-describedby"):
                val = " ".join(names.get(i, i) for i in val.split())
            e.set(k, URL.sub(lambda m: "url(#%s)" % names[m[1]], val))


def style_dict(value):
    return {k.strip().lower(): v.strip() for decl in value.split(";") if ":" in decl
            for k, v in [decl.split(":", 1)]}


def set_look(e, changes, force_inline=False):
    for k, v in changes.items():
        need(k in LOOK, "unsupported style property: " + k)
        e.set(k, fmt(v))
    inline = style_dict(e.get("style", ""))
    if force_inline or inline or e.get("class"):
        inline.update({k: fmt(v) for k, v in changes.items()})
        e.set("style", ";".join(k + ":" + v for k, v in inline.items()))


def select(root, selector):
    if selector.startswith("#"):
        return [e for e in root.iter() if e.get("id") == selector[1:]]
    if selector.startswith("."):
        return [e for e in root.iter() if selector[1:] in e.get("class", "").split()]
    return [e for e in root.iter() if tag(e) == selector]


def colour(value):
    """Exact 8-bit sRGB comparison including alpha. Leave opaque syntax (URLs, variables) intact."""
    s = value.strip()
    v = s.lower()
    if re.fullmatch(r"#(?:[\da-f]{3,4}|[\da-f]{6}|[\da-f]{8})", v):
        digits = v[1:]
        if len(digits) <= 4:
            digits = "".join(c+c for c in digits)
        return "#" + digits + ("ff" if len(digits) == 6 else "")
    m = re.fullmatch(r"rgba?\(\s*(.*?)\s*\)", v, re.S)
    if m:
        components = re.split(r"\s*[,/]\s*|\s+", m[1])
        if len(components) in (3, 4):
            try:
                def channel(i, c):
                    scale = 100 if c.endswith("%") else 1 if i == 3 else 255
                    value = float(c.removesuffix("%")) / scale
                    need(math.isfinite(value) and 0 <= value <= 1, "color component out of range")
                    return int(255 * value + .5)
                digits = "".join("%02x" % channel(i, c) for i, c in enumerate(components))
                return "#" + digits + ("ff" if len(components)==3 else "")
            except ValueError:
                return s
    if v == "transparent":
        return "#00000000"
    return v if v.isalpha() else s


def paint(root, replacements, exclude=()):
    """Scope substitutions to this master, taking the winning inline declaration once."""
    rules, hits = {}, dict.fromkeys(replacements, 0)
    for k, v in replacements.items():
        source = colour(k)
        need(source not in rules, f"duplicate equivalent paint rule for {k}")
        rules[source] = k, str(v)
    skip = set()
    for key in exclude:
        found = select(root, "#" + key)
        need(len(found) == 1, f"missing paint exclusion #{key}")
        skip.update(found[0].iter())
    for e in root.iter():
        if e in skip or not rules:
            continue
        inline = style_dict(e.get("style",""))
        modified = False
        for name in PAINT:
            value = inline.get(name, e.get(name))
            if value is None:
                continue
            base = re.sub(r"\s*!important\s*$", "", value, flags=re.I)
            k = colour(base)
            if k not in rules:
                continue
            rule, target = rules[k]
            hits[rule] += 1
            if name in inline:
                inline[name] = target + value[len(base):]
                modified = True
                if e.get(name) and colour(e.get(name)) == k:
                    e.set(name, target)
            else:
                e.set(name, target)
        if modified:
            e.set("style", ";".join(k+":"+v for k,v in inline.items()))
    return hits


def inline_simple_css(root):
    """Isolate small stand-alone icons. Refuse to guess combinators or CSS inheritance."""
    sheets = [(p, c) for p in root.iter() for c in p if tag(c) == "style"]
    if not sheets:
        return
    rules = []
    for parent, sheet in sheets:
        text = re.sub(r"/\*.*?\*/", "", sheet.text or "", flags=re.S)
        need("@" not in text and "!" not in text and not re.sub(r"[^{}]+\{[^{}]*\}", "", text).strip(),
             "flatten complex CSS in the asset first")
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
            for sel in selectors.split(","):
                sel = sel.strip()
                need(re.fullmatch(r"[.#]?[\w-]+", sel), f"flatten CSS selector {sel} in the asset first")
                rules.append((2 if sel.startswith("#") else 1 if sel.startswith(".") else 0, sel, style_dict(body)))
        parent.remove(sheet)
    by_node = {}
    for _, sel, styles in sorted(rules, key=lambda r: r[0]):
        for e in select(root, sel):
            by_node.setdefault(e, {}).update(styles)
    for e, result in by_node.items():
        result.update(style_dict(e.get("style", "")))
        e.set("style", ";".join(k + ":" + v for k, v in result.items()))


def zero(value):
    try:
        return float(re.sub(r"(?:px|pt|%)$", "", value.strip())) <= 0
    except ValueError:
        return False


def has_art(root):
    """Reject impossible paint, including inherited opacity and transparent solid colors."""
    ids = {el.get("id"): el for el in root.iter() if el.get("id")}
    def visible(el, trail, inherited, via_use=False):
        t = tag(el)
        if el in trail or t in {"defs","mask","clipPath","marker","pattern","metadata","title","desc","style"}:
            return False
        if t == "symbol" and not via_use:
            return False
        direct = {**el.attrib, **style_dict(el.get("style", ""))}
        if direct.get("display","").strip() == "none" or zero(direct.get("opacity", "1")):
            return False
        a = dict(inherited)
        for k in inherited:
            if direct.get(k,"inherit") not in ("inherit","unset"):
                a[k] = re.sub(r"\s*!important\s*$", "", direct[k], flags=re.I).strip()
        if t == "use":
            key = el.get("href", el.get("{%s}href" % XL, ""))[1:]
            return key in ids and visible(ids[key], trail | {el}, a, True)
        if t in {"path", "rect", "circle", "line", "ellipse", "polyline", "polygon", "text", "image"}:
            if a["visibility"] in ("hidden", "collapse"):
                return False
            if t == "image":
                return bool(el.get("href") or el.get("{%s}href" % XL))
            if t == "path" and not direct.get("d", "").strip():
                return False
            if t == "text" and not "".join(el.itertext()).strip():
                return False
            if t in ("polyline", "polygon") and not direct.get("points"):
                return False
            def ink(key):
                v = a[key]
                col = colour(a["color"] if v.lower()=="currentcolor" else v)
                return col != "none" and not re.fullmatch(r"#[0-9a-f]{6}00", col) and not zero(a[key+"-opacity"])
            return (t != "line" and ink("fill")) or (ink("stroke") and not zero(a["stroke-width"]))
        return any(visible(child, trail | {el}, a) for child in el)
    return visible(root, set(), {"fill":"black","stroke":"none","color":"black","visibility":"visible",
                                 "fill-opacity":"1","stroke-opacity":"1","stroke-width":"1"})


def extract(raw, spec):
    """Read one standalone source. Store its native primitives in a local-coordinate group."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n") or raw.startswith(b"\xff\xd8"):
        need(not spec.get("paint") and not spec.get("fragment"), "do not silently recolor a bitmap")
        mime = "png" if raw.startswith(b"\x89") else "jpeg"
        if mime == "png":
            import struct
            w, h = struct.unpack(">II", raw[16:24])
            try:
                from PIL import Image
                from io import BytesIO
                im = Image.open(BytesIO(raw))
                need(im.convert("RGBA").getchannel("A").getbbox(), "transparent PNG asset")
            except ImportError:
                pass
        else:
            try:
                from PIL import Image
                from io import BytesIO
                w, h = Image.open(BytesIO(raw)).size
            except ImportError:
                w, h = spec["pixels"]
        need(w > 0 and h > 0, "empty image")
        g = add(None, "g")
        el = add(g, "image", x=0, y=0, width=w, height=h, preserveAspectRatio="xMidYMid meet")
        el.set("{%s}href" % XL, "data:image/%s;base64," % mime + base64.b64encode(raw).decode())
        return g, [0, 0, w, h], mime
    root = parse_svg(raw)
    inline_simple_css(root)
    if spec.get("fragment"):
        matches = select(root, "#" + spec["fragment"])
        need(len(matches) == 1, "missing fragment " + spec["fragment"])
        part = matches[0]
        need(tag(part) in ("g", "symbol", "svg"), "extract one group, svg or symbol")
        vb = spec.get("viewBox") or view(part)
        # Keep sibling definitions such as gradients, but never duplicate the chosen symbol.
        import copy
        group = copy.deepcopy(part)
        for defs in root:
            if tag(defs) == "defs" and defs is not part:
                extra = copy.deepcopy(defs)
                for parent in extra.iter():
                    for child in list(parent):
                        if child.get("id") == spec["fragment"]:
                            parent.remove(child)
                group.insert(0, extra)
        root = group
    else:
        vb = spec.get("viewBox") or view(root)
    root.tag = "{%s}g" % SVG
    # A sprite's tail belongs to the parent sheet, not to the extracted symbol.
    root.tail = None
    for key in ("viewBox", "width", "height", "x", "y", "version", "preserveAspectRatio"):
        root.attrib.pop(key, None)
    hits = paint(root, spec.get("paint", {}), spec.get("paint_exclude", []))
    if hits:
        spec["paint_hits"] = hits
    guard(root)
    need(has_art(root), "empty, hidden or definition-only SVG asset")
    return root, vb, "svg"

def canvas_box(root, element, box):
    """Resolve a local box to the root viewBox, or return None for unsupported viewports/CSS."""
    parents = {ch: par for par in root.iter() for ch in par}
    x, y, w, h = box
    pts = [(x,y), (x+w,y), (x+w,y+h), (x,y+h)]
    el = element
    while el is not root:
        if tag(el) == "svg" or "transform" in style_dict(el.get("style", "")):
            return None
        text = el.get("transform", "")
        pat = r"([a-zA-Z]+)\s*\(([^()]*)\)"
        if re.sub(pat, "", text).strip(" \t\n,"):
            return None
        for name, data in reversed(re.findall(pat, text)):
            try:
                nums = [float(v) for v in re.split(r"[\s,]+", data.strip())]
            except ValueError:
                return None
            if not nums:
                return None
            if name == "matrix" and len(nums) == 6:
                a, b, c, d, e, f = nums
            elif name == "translate" and len(nums) in (1, 2):
                a, b, c, d, e, f = 1, 0, 0, 1, nums[0], nums[1] if len(nums)==2 else 0
            elif name == "scale" and len(nums) in (1, 2):
                a, b, c, d, e, f = nums[0], 0, 0, nums[-1], 0, 0
            elif name == "rotate" and len(nums) in (1, 3):
                ox, oy = nums[1:] or (0, 0)
                u = math.radians(nums[0])
                a = d = math.cos(u)
                b = math.sin(u)
                c = -b
                e, f = ox-a*ox-c*oy, oy-b*ox-d*oy
            elif name in ("skewX", "skewY") and len(nums) == 1:
                k = math.tan(math.radians(nums[0]))
                a, b, c, d, e, f = 1, k if name == "skewY" else 0, k if name == "skewX" else 0, 1, 0, 0
            else:
                return None
            pts = [(a*x+c*y+e, b*x+d*y+f) for x, y in pts]
        el = parents[el]
    xs, ys = zip(*pts)
    return [min(xs), min(ys), max(xs)-min(xs), max(ys)-min(ys)]
