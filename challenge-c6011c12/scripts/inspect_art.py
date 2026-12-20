"""Rendered contribution of each placed instance, label and connector. No external services."""
import io
import time
from geometry import style_for
from layout import approx_width
from render import engine
from svgkit import canvas_box, need, parse_svg, select, tag, xml, zero


def intersect(a,b):
    x, y = max(a[0],b[0]), max(a[1],b[1])
    r, s = min(a[2],b[2]), min(a[3],b[3])
    return (x,y,r,s) if r>x and s>y else None


def area(r):
    return 0 if not r else (r[2]-r[0])*(r[3]-r[1])


def extent(b):
    return (b[0],b[1],b[0]+b[2],b[1]+b[3])


def ancestry(el, parents):
    while el is not None:
        yield el
        el = parents.get(el)


def measurements(root, text, parents):
    """Conservative fallback when there is no renderer. Do not turn an estimate into a rejection."""
    rows = []
    attrs = style_for(text, parents)
    try:
        for line in list(text) if len(text) and not (text.text or "").strip() else [text]:
            a = style_for(line, parents)
            x = float(line.get("x",text.get("x","0")))
            y = float(line.get("y",text.get("y","0")))
            size = float(a.get("font-size","16").removesuffix("px"))
            anchor = {"middle":.5,"start":0,"end":1}[a.get("text-anchor",attrs.get("text-anchor","start"))]
            width = approx_width("".join(line.itertext()), size)
            rect = canvas_box(root, line, [x-anchor*width,y-.85*size,width,1.08*size])
            if rect is not None and width:
                rows.append(extent(rect))
    except (ValueError,KeyError):
        pass
    return rows


def muted(root, el):
    old = dict(el.attrib)
    try:
        el.set("display","none")
        el.set("style",el.get("style","").rstrip(";")+";display:none")
        return xml(root)
    finally:
        el.attrib.clear()
        el.attrib.update(old)


def compare_regions(original, regions, vb, png, log, warnings):
    """Compare immutable user-specified rectangles at the exact final sampling factor."""
    import math
    need(original, "protect_regions requires a source SVG")
    try:
        from PIL import Image
    except ImportError:
        warnings.append("Pillow unavailable, check all protected regions on matched previews")
        return []
    parse_svg(original)
    w,h = log["pixels"]
    before = engine(log["renderer"], original, w, h, factor=log["sampling"])
    images = [Image.open(io.BytesIO(data)).convert("RGBA").convert("RGBa") for data in (before,png)]
    result = []
    for label,box in regions.items():
        x,y,r,b = extent(box)
        need(vb[0]<=x<r<=vb[0]+vb[2] and vb[1]<=y<b<=vb[1]+vb[3],
             f"invalid protected region {label}")
        rect = (math.floor((x-vb[0])*w/vb[2]),math.floor((y-vb[1])*h/vb[3]),
                math.ceil((r-vb[0])*w/vb[2]),math.ceil((b-vb[1])*h/vb[3]))
        a,z = [image.crop(rect).tobytes() for image in images]
        need(a==z, f"protected pixels changed in {label} at {rect}")
        result.append({"region":label,"rect_px":rect,"identical":True})
    return result


def audit(root, info, evidence, warnings, png=None, render=None, deadline=None):
    parents = {e:p for p in root.iter() for e in p}
    targets = []
    for node in info["nodes"]:
        holder, = select(root, "#"+node["svg_id"])
        frames = [e for e in holder if e.get("data-asset-id") is not None]
        need([el.get("data-asset-id") for el in frames] == node["assets"],
             f"node {node['id']}: placed art differs from stage")
        for i, el in enumerate(frames):
            name = f"node {node['id']} asset {node['assets'][i]}[{i+1}]"
            for ancestor in ancestry(el,parents):
                a = style_for(ancestor,{})
                need(not zero(a.get("opacity","1")) and a.get("display") != "none", name+": hidden by ancestor")
            box = canvas_box(root,holder,node["boxes"][i])
            targets.append(("art",name,el,box))
    skip = {"defs","symbol","clipPath","mask","marker","pattern"}
    for el in root.iter():
        if tag(el) != "text" or not "".join(el.itertext()).strip():
            continue
        chain = list(ancestry(el,parents))
        if any(tag(e) in skip or "data-asset-id" in e.attrib for e in chain):
            continue
        ident = next((e.get("data-node-id") for e in chain if e.get("data-node-id")), el.get("id",""))
        label = "".join(el.itertext())[:65]
        targets.append(("text",f"label {ident} {label!r}",el,None))
    if "source" in info:
        edges = [select(root,c["select"])[c.get("index",0)] for c in info.get("connectors",[])]
    else:
        edges = [e for e in root.iter() if e.get("data-from") is not None and e.get("data-to") is not None]
    for edge, c in zip(edges,info.get("connectors",[])):
        targets.append(("edge",f"edge {c['from']} -> {c['to']}",edge,None))

    vb = info["viewBox"]
    observed = evidence["visible"] = []
    masks, fallback = [], []
    original = None
    if png:
        w, h = render["pixels"]
        try:
            from PIL import Image, ImageChops
            def image(raw):
                return Image.open(io.BytesIO(raw)).convert("RGBA").convert("RGBa")
            original = image(png)
        except ImportError:
            warnings.append("no Pillow: compare visible ink, overlap and clipping in final preview")
    else:
        warnings.append("SVG-only: inspect clipping, fonts, arrow clearance and every visible instance in preview")
    for kind,name,el,box in targets:
        if kind == "text":
            fallback.append((name,measurements(root,el,parents)))
        if original is None:
            continue
        if deadline and time.monotonic() > deadline:
            warnings.append(f"visual probe time limit, {len(observed)}/{len(targets)} checked. Inspect remaining objects from {name}")
            original = None
            continue
        raw = engine(render["renderer"], muted(root,el), w, h)
        diff = ImageChops.difference(original, image(raw))
        r,g,b,a = diff.split()
        delta = ImageChops.lighter(ImageChops.lighter(r,g), ImageChops.lighter(b,a))
        bounds = delta.getbbox()
        if bounds is None:
            if kind == "art" or (kind == "text" and "source" not in info):
                raise ValueError(f"{name}: no visible pixels (transparent, occluded, clipped or missing glyphs)")
            warnings.append(f"{name}: no visible pixels, inspect occlusion/font/clip")
            continue
        visible = sum(delta.histogram()[1:])
        observed.append({"part":name,"pixels":visible,"bounds_px":list(bounds)})
        if kind == "art" and box:
            # A contribution far outside the appointed area is not evidence of a correct placement.
            x,y,u,v = extent(box)
            slot = (max(0,int((x-vb[0])*w/vb[2])-1),max(0,int((y-vb[1])*h/vb[3])-1),
                    min(w,int((u-vb[0])*w/vb[2])+2),min(h,int((v-vb[1])*h/vb[3])+2))
            need(intersect(slot,bounds) and delta.crop(slot).getbbox(), f"{name}: no visible ink in assigned slot")
        if kind == "text" and (bounds[0]<=0 or bounds[1]<=0 or bounds[2]>=w or bounds[3]>=h):
            warnings.append(f"{name}: ink touches canvas edge at {bounds}")
        # Exclude faint antialiasing fringes from the collision test.
        ink = delta.point(lambda i: 255 if i>8 else 0)
        core = ink.getbbox()
        if core:
            masks.append((kind,name,core,ink.crop(core)))
        else:
            warnings.append(f"{name}: barely visible contrast, check at publication size")
    if original is None:
        for j,(first,rows) in enumerate(fallback):
            for other,lines in fallback[:j]:
                if any(intersect(a,b) for a in rows for b in lines):
                    warnings.append(f"possible text overlap {first} / {other}, inspect actual font")
    for i,(kind,name,box,ink) in enumerate(masks):
        if kind != "text":
            continue
        for j,(k,other,rect,mask) in enumerate(masks):
            if k=="text" and j>=i:
                continue
            overlap = intersect(box,rect)
            if not overlap:
                continue
            # Check real ink of the other object within the text's bounds. A bent arrow
            # may enclose the whole label in its bounding box without touching it.
            l,t,r,b = overlap
            crop = mask.crop((l-rect[0],t-rect[1],r-rect[0],b-rect[1]))
            if not crop.getbbox():
                continue
            message = f"overlap {name} / {other} at pixels {overlap}"
            if k == "text" and "source" not in info and area(overlap) > .25*min(area(box),area(rect)):
                raise ValueError(message + ". Move label_xy or break the line without changing the wording")
            warnings.append("inspect "+message)


def compare_looks(root, info, reference, warnings):
    """Compare like roles across figures without treating allowed local overrides as errors."""
    from svgkit import colour
    parents = {e:p for p in root.iter() for e in p}

    def record(group, description, values):
        key = group, description
        base, first = reference.setdefault(key,(values,info["id"]))
        for attr, val in values.items():
            if attr in base and val != base[attr]:
                warnings.append(f"compare {group} {description} {attr}={val} vs {base[attr]} in {first}")

    for n in info["nodes"]:
        caption = None
        if "label_ref" in n:
            ref = n["label_ref"]
            caption = (select(root,"#"+ref)[0] if isinstance(ref,str) else select(root,"text")[ref])
        elif "source" not in info:
            holder = select(root,"#"+n["svg_id"])[0]
            caption = next((e for e in holder if tag(e)=="text"),None)
        if caption is not None:
            a = style_for(caption,parents)
            look = {"family":a.get("font-family","default").strip().lower(),
                    "weight":{"normal":"400","bold":"700"}.get(a.get("font-weight"),a.get("font-weight","400")),
                    "size":a.get("font-size","16").removesuffix("px"),
                    "fill":colour(a.get("fill","black"))}
            record("caption",n["stage"],look)

    if "source" in info:
        connectors = [select(root,r["select"])[r.get("index",0)] for r in info.get("connectors",[])]
    else:
        connectors = [e for e in root.iter() if e.get("data-from") is not None and e.get("data-to") is not None]
    for line in connectors:
        a = style_for(line,parents)
        record("connector",a.get("stroke-dasharray","solid"),{
            "stroke":colour(a.get("stroke","none")),
            "width":a.get("stroke-width","1").removesuffix("px"),
            "cap":a.get("stroke-linecap","butt")})
