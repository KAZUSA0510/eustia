"""Render a small, replayable SVG from exactly the numerical records saved beside it."""
from html import escape
import math
import shutil
import subprocess
import unicodedata
from sources import known, require, dump


def label(group):
    return " · ".join(str(x) for x in group.values()) or "All"


def length(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(s))


def limits(nums):
    lo, hi = min(nums), max(nums)
    gap = (hi-lo) * .06 if lo != hi else max(abs(lo) * .05, .5)
    return (max(0,lo-gap) if lo>=0 else lo-gap,
            min(0,hi+gap) if hi<=0 and lo<0 else hi+gap)


def fmt(v):
    return "—" if v is None else f"{v:.6g}"


def render(p, stats, rows, members, dest):
    fig = p.get("figure", {})
    known(fig, "x y title", "figure")
    x, y = fig.get("x"), fig.get("y", p["metrics"][0])
    require(y in p["metrics"], "figure y must be a metric")
    if x:
        require(x != y and p["fields"][x]["type"] in ("number", "integer"), "invalid scatter x")
    def axis(c):
        unit = p["fields"][c].get("unit")
        return c + (f" ({unit})" if unit else "")
    groups = [s for s in stats if s["metric"] == y and bool(s["group"]) == bool(p["by"]) and s["n"]]
    records = {r["_record"]:r for r in rows}
    data = []
    for s in groups:
        for i in members[s["id"]]:
            if not x or records[i][x] is not None:
                data.append(dict(record=i, series=s["id"], x=records[i][x] if x else None, y=records[i][y]))
    require(data, "no eligible observations for figure")
    ids = list(dict.fromkeys(r["series"] for r in data))
    groups = [s for s in groups if s["id"] in ids]
    require(len(groups) <= (8 if x else 50), "too many series; facet or choose another display")
    kind = "scatter" if x else "distribution"
    title = fig.get("title") or (axis(y) + (f" vs {axis(x)}" if x else "") +
                                 (" by " + " · ".join(p["by"]) if p["by"] else ""))
    labels = [label(s["group"]) for s in groups]
    desc = ("Paired observations · coincident points may overlap" if x else
            "Points: observations     Box: Q1–Q3     Line: median     Diamond: mean     Whiskers: min–max")
    dump(dest/"plot.json", dict(kind=kind, x=x, y=y, title=title, legend=desc,
                                series={s["id"]:s["group"] for s in groups}, points=data))
    w = max(1060, 130+length(title)*14, 890+max(map(length, labels))*10,
            140+length(axis(x or y))*10)
    h = max(630, 220 + len(ids)*34) if x else 200+84*len(ids)
    pieces = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img">',
              f'<title>{escape(title)}</title><desc>{escape(desc)}</desc>',
              '<rect width="100%" height="100%" fill="#ffffff"/>',
              '<g font-family="DejaVu Sans, Noto Sans CJK SC, sans-serif">']
    def text(a, b, s, size=15, anchor="start", color="#193342", weight=400):
        pieces.append(f'<text x="{a}" y="{b}" fill="{color}" font-size="{size}" font-weight="{weight}" '
                      f'text-anchor="{anchor}">{escape(str(s))}</text>')
    def line(a, b, c, d, color="#dce6eb", size=1):
        pieces.append(f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}" stroke="{color}" stroke-width="{size}"/>')
    def point(a, b, col, tip):
        pieces.append(f'<circle cx="{a:.3f}" cy="{b:.3f}" r="3.5" fill="{col}" opacity=".55">'
                      f'<title>{escape(tip)}</title></circle>')
    text(34, 41, title, 25, weight=700)
    text(34, 71, desc, 15, color="#426276")
    top, bottom = 112, h-80
    left = 155 if x else 74+max(map(length, labels))*10
    right = w-(152+max(map(length, labels))*10 if x else 65)
    lo, hi = limits([r["x" if x else "y"] for r in data])
    def X(v):
        return left+(v-lo)*(right-left)/(hi-lo)
    def grid(a, b, count=6):
        desired = (b-a)/count
        scale = 10**math.floor(math.log10(desired))
        step = min((scale*t for t in (1,2,2.5,5,10)), key=lambda s:abs(s-desired))
        for i in range(math.ceil(a/step),math.floor(b/step)+1):
            yield i*step
    def tick(v, a, b):
        ticks = list(grid(a,b))
        for d in range(4, 17):
            if len(set(f"{n:.{d}g}" for n in ticks)) == len(ticks):
                return f"{v:.{d}g}"
        return str(v)
    for val in grid(lo, hi):
        line(X(val), top, X(val), bottom)
        text(X(val), bottom+24, tick(val, lo, hi), 14, "middle")
    line(left, bottom, right, bottom, "#849fab")
    text((left+right)/2, bottom+56, axis(x or y), 16, "middle", weight=600)
    colors = ["#00786e","#c45221","#3a60a4","#8a4e99","#8a690a","#8b2e48","#52792d","#55616f"]
    if x:
        yl,yh = limits([r["y"] for r in data])
        def Y(v):
            return bottom-(v-yl)*(bottom-top)/(yh-yl)
        text(34, 101, axis(y), 15, weight=600)
        for val in grid(yl, yh):
            line(left, Y(val), right, Y(val))
            text(left-12, Y(val)+5, tick(val,yl,yh), 14, "end")
    for j, s in enumerate(groups):
        subset = [r for r in data if r["series"] == s["id"]]
        col = colors[j % len(colors)] if x else colors[0]
        if x:
            b = top+j*34+10
            point(right+24, b-5, col, labels[j])
            text(right+38, b, f"{labels[j]}  n={len(subset)}", 14)
            for r in subset:
                point(X(r["x"]), Y(r["y"]), col, f"#{r['record']}  ({r['x']}, {r['y']})")
        else:
            b = top+j*84+42
            text(left-20,b-4,labels[j],16,"end",weight=600)
            text(left-20,b+17,f"n={len(subset)}",14,"end","#426276")
            line(X(s["min"]),b,X(s["max"]),b,col,2)
            for value in (s["min"],s["max"]):
                line(X(value),b-8,X(value),b+8,col,2)
            pieces.append(f'<rect x="{X(s["q1"])}" y="{b-16}" width="{X(s["q3"])-X(s["q1"])}" '
                          f'height="32" stroke="{col}" fill="#d3eee8"/>')
            for r in subset:
                point(X(r["y"]),b+((r["record"]*17)%45)-22,col,f"#{r['record']}  {r['y']}")
            line(X(s["median"]),b-18,X(s["median"]),b+18,"#163349",3)
            pieces.append(f'<path d="M {X(s["mean"])} {b-8} l8 8 -8 8 -8 -8 Z" stroke="white" fill="#c45221"/>')
    pieces.append("</g></svg>")
    (dest/"figure.svg").write_text("\n".join(pieces), encoding="utf-8")
    return dict(path="figure.svg", data="plot.json", kind=kind, x=x, y=y, points=len(data), legend=desc)


def preview(dest):
    src, dst = dest/"figure.svg", dest/"figure.png"
    if shutil.which("rsvg-convert"):
        subprocess.run(["rsvg-convert", str(src), "-o", str(dst)], check=True, timeout=20)
    elif shutil.which("inkscape"):
        subprocess.run(["inkscape", str(src), "--export-filename="+str(dst)], check=True, timeout=20)
    else:
        try:
            import cairosvg
        except (ImportError, OSError):
            return None
        cairosvg.svg2png(url=str(src), write_to=str(dst))
    require(dst.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "invalid PNG preview")
    return "figure.png"
