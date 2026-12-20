"""Compact inventory for local case files. Read case.json and task.md themselves as well."""
import argparse
from collections import Counter
from importlib.util import find_spec
import json
from pathlib import Path
import shutil

from svgkit import PAINT, parse_svg, read_json, sha, style_dict, tag, text_list, view

PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}


def inventory(path, limit):
    raw = path.read_bytes()
    ext = path.suffix.lower()
    obj = dict(path=str(path), bytes=len(raw), sha256=sha(raw))
    if ext == ".svg":
        root = parse_svg(raw, check=False)
        nodes = list(root.iter())
        text = text_list(root)
        paint, fonts, widths = Counter(), Counter(), Counter()
        linked, ids = [], []
        for e in nodes:
            attrs = {**e.attrib, **style_dict(e.get("style", ""))}
            paint.update(str(v) for k, v in attrs.items() if k in PAINT)
            if "font-family" in attrs:
                fonts.update([attrs["font-family"]])
            if "stroke-width" in attrs:
                widths.update([attrs["stroke-width"]])
            if e.get("id") or tag(e) in ("image", "use"):
                row = {k: attrs[k] for k in ("id", "class", "x", "y", "width", "height", "transform") if k in attrs}
                row["tag"] = tag(e)
                for k, v in e.attrib.items():
                    if k.split("}")[-1] == "href":
                        row["href"] = v[:80] if not v.startswith("data:") else v.split(",")[0]
                        if not v.startswith(("#", "data:")):
                            linked.append(v[:80])
                ids.append(row)
        obj.update(elements=Counter(tag(e) for e in nodes), texts=text[:limit], text_count=len(text),
                   paints=paint.most_common(12), fonts=fonts.most_common(8), strokes=widths.most_common(8),
                   ids_and_uses=ids[:limit], id_or_use_count=len(ids), links=linked[:limit])
        try:
            obj["viewBox"] = view(root)
        except ValueError as err:
            obj["warning"] = str(err)
    elif ext in PICTURES:
        try:
            from PIL import Image
            image = Image.open(path).convert("RGBA")
            obj["pixels"], obj["alpha_bounds"] = image.size, image.getchannel("A").getbbox()
            image.thumbnail((224, 224))
            colors = image.getdata() if not hasattr(image, "get_flattened_data") else image.get_flattened_data()
            c = Counter("#%02X%02X%02X" % (r, g, b) for r, g, b, a in colors if a >= 235)
            obj["sampled_opaque"] = c.most_common(10)
        except ImportError:
            obj["warning"] = "Pillow absent, inspect image directly"
    elif path.name == "case.json":
        case = read_json(path)
        obj.update(case_id=case.get("case_id"), keys=list(case), output_contract=case.get("output_contract"))
    return obj


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("paths", type=Path, nargs="+")
    p.add_argument("--limit", type=int, default=20)
    args = p.parse_args()
    print(json.dumps({"modules": [k for k in ("resvg_py", "cairosvg", "PIL", "jsonschema") if find_spec(k)],
                      "tools": [k for k in ("rsvg-convert", "inkscape", "node", "fc-match") if shutil.which(k)]}))
    for source in args.paths:
        for path in ([source] if not source.is_dir() else sorted(source.rglob("*"))):
            if path.is_dir() or path.is_symlink():
                continue
            try:
                row = inventory(path, args.limit)
            except Exception as exc:
                row = dict(path=str(path), error=str(exc))
            print(json.dumps(row, ensure_ascii=False))
