"""Compile a series plan into native SVGs, actual previews, and a portable style/asset map."""
import argparse
import time
from collections import defaultdict
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

from inspect_art import audit as visibility, compare_regions, compare_looks
from geometry import check_edges
from svgkit import parse_svg, extract, guard, js, need, outpath, read_json, sha, xml
from layout import DEFAULTS, Figure, bounds, resolve
from render import preview

VERSION = "science-series/1"


def load_bank(plan, base):
    prev = read_json(base / plan["inherit"]) if plan.get("inherit") else {}
    need(not prev or prev.get("format") == VERSION, "inherit expects a compatible series config")
    style = {**DEFAULTS, **prev.get("style", {})}
    additions = dict(plan.get("style", {}))
    palette = additions.pop("palette", {})
    need(not prev or all(k not in style["palette"] or style["palette"][k] == v for k,v in palette.items()),
         "confirmed palette color changed")
    style["palette"] = {**style["palette"], **palette}
    need(not prev or all(k not in style or style[k] == v for k, v in additions.items()),
         "confirmed style changed. For an approved redesign start a new version, without inherit")
    style.update(additions)
    stages = dict(prev.get("stages", {}))
    for k, data in plan.get("stages", {}).items():
        obj = {"asset": data} if isinstance(data, str) else data
        need(k not in stages or stages[k] == obj, f"confirmed stage remapped: {k}")
        stages[k] = obj
    inverse = defaultdict(list)
    for k, item in stages.items():
        need(("assets" in item) != ("asset" in item), f"stage {k} needs asset OR assets")
        keys = item.get("assets", [item.get("asset")])
        need(isinstance(keys, list), f"stage {k}: assets needs a list")
        for key in keys:
            if k not in inverse[key]:
                inverse[key].append(k)
    bank = {}
    specs = dict(prev.get("assets", {}))
    for key, spec in plan.get("assets", {}).items():
        need(key not in specs, f"asset already inherited: {key}")
        specs[key] = {"file": spec} if isinstance(spec, str) else spec
    for key, spec in specs.items():
        need(isinstance(key, str) and key.strip(), "asset id must be a nonempty string")
        if key in prev.get("assets", {}) and "master_xml" in spec:
            g = ET.fromstring(spec["master_xml"])
            guard(g)
            meta = dict(spec)
        else:
            opt = dict(spec)
            opt["paint"] = {k: resolve(style, v) for k, v in spec.get("paint", {}).items()}
            if "svg" in spec:
                raw = spec["svg"].encode()
            else:
                raw = (base / spec["file"]).read_bytes()
            need("sha256" not in spec or spec["sha256"] == sha(raw), f"{key}: source changed")
            try:
                g, vb, kind = extract(raw, opt)
            except ValueError as exc:
                uses = [f"{f['id']}/{n['id']}" for f in plan["figures"] for n in f["nodes"]
                        if n["stage"] in inverse.get(key, [])]
                raise ValueError(f"asset {key} at figure/node {', '.join(uses)}: {exc}") from exc
            meta = dict(spec, viewBox=bounds(vb), kind=kind, sha256=sha(raw))
            if "paint_hits" in opt:
                meta["paint_hits"] = opt["paint_hits"]
            if plan.get("portable", True):
                meta.pop("svg", None)
                meta["master_xml"] = xml(g).decode()
        digest = sha(xml(g))
        need(meta.get("master_sha256", digest) == digest, f"{key}: master changed")
        meta["master_sha256"] = digest
        if not plan.get("portable", True) and ("file" in meta or "svg" in meta):
            meta.pop("master_xml", None)
        bank[key] = (meta, g)
    need(not (set(inverse)-set(bank)), f"unresolved asset IDs: {set(inverse)-set(bank)}")
    mode = plan.get("mode", prev.get("mode", "inline"))
    need(mode in ("inline", "use"), "mode must be inline or use")
    config = {"format": VERSION, "style": style, "mode": mode, "stages": stages,
              "asset_to_stage": dict(inverse), "assets": {k: v[0] for k, v in bank.items()},
              "figures": []}
    return config, bank


def build(plan_path, out, report=None, renderer="auto"):
    plan_path, out = Path(plan_path).resolve(), Path(out).resolve()
    plan = read_json(plan_path)
    base = plan_path.parent
    config, bank = load_bank(plan, base)
    files, issues, render_log, audit = {}, [], {}, []
    for key, (meta, _) in bank.items():
        for old, n in meta.get("paint_hits", {}).items():
            if n == 0:
                issues.append(f"asset {key}: unmatched paint {old}, inspect source declarations and target areas")
    inputs = {plan_path}
    for name in [plan.get("inherit")] + [f.get("source") for f in plan["figures"]] + [
            spec.get("file") for spec in config["assets"].values()]:
        if name:
            inputs.add((base / name).resolve())
    def put(name, raw, ext):
        path = outpath(out, name)
        need(path.suffix.lower() == ext and path not in files and path != out / "result.json",
             f"bad suffix, reserved or duplicate output: {name}")
        need(path not in inputs, "output would overwrite an input or a confirmed master: " + name)
        files[path] = raw

    looks = {}
    figs = plan["figures"]
    probe_budget = float(plan.get("probe_seconds", 90))
    need(figs and len(set(f["id"] for f in figs)) == len(figs), "missing figures or duplicate ids")
    for f in figs:
        try:
            fig = Figure(f, config["style"], config["stages"], bank, config["mode"], base)
            raw, info, warnings = fig.build()
            put(f["svg"], raw, ".svg")
            doc = parse_svg(raw)
            evidence = {"id": f["id"], "edges": check_edges(doc, info, warnings)}
            evidence["paint"] = [{"node": n["id"], "asset": key, "occurrence": i+1,
                                  "hits":bank[key][0]["paint_hits"]}
                                 for n in info["nodes"] for i,key in enumerate(n["assets"])
                                 if "paint_hits" in bank[key][0]]
            audit.append(evidence)
            info.update(id=f["id"], svg=f["svg"])
            compare_looks(doc, info, looks, warnings)
            png, log = None, None
            if f.get("png"):
                png, log = preview(raw, f.get("pixels"), renderer)
                put(f["png"], png, ".png")
                info.update(png=f["png"], pixels=log["pixels"])
                render_log[f["png"]] = log
            elif plan.get("probe_svg") or f.get("protect_regions"):
                png, log = preview(raw, f.get("pixels"), renderer)
            if log:
                warnings.extend(log["glyph_review"])
            if f.get("protect_regions"):
                evidence["protected"] = compare_regions(fig.original, f["protect_regions"], info["viewBox"],
                                                        png, log, warnings)
                info["protect_regions"] = f["protect_regions"]
            begin = time.monotonic()
            visibility(doc, info, evidence, warnings, png, log, begin + probe_budget)
            probe_budget -= time.monotonic()-begin
            issues.extend([str(f["id"]) + ": " + w for w in warnings])
            config["figures"].append(info)
        except Exception as exc:
            raise ValueError(f"figure {f.get('id')}: {exc}") from exc
    config_name = plan.get("config", "series.json")
    if config_name:
        put(config_name, js(config), ".json")
    summary = {"files": {dest.relative_to(out).as_posix(): sha(data) for dest, data in files.items()},
               "figures": [{k: f.get(k) for k in ("id", "node_count", "asset_counts", "svg", "png")}
                           for f in config["figures"]], "render": render_log, "warnings": issues, "audit": audit}
    if report:
        report = Path(report).resolve()
        need(out not in report.parents and report not in inputs and report != out, "keep QA report separate from inputs and delivery")
    # Do not publish partial figures on a content, contract or renderer failure.
    for dest, raw in files.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
    if report:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_bytes(js(summary))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("--out", required=True)
    parser.add_argument("--report", help="hash manifest, keep in work/")
    parser.add_argument("--renderer", default="auto")
    args = parser.parse_args()
    result = build(args.plan, args.out, args.report, args.renderer)
    if args.report:
        result = {"figures": result["figures"], "warnings": result["warnings"], "report":args.report}
    print(js(result).decode())


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Build failed ({type(exc).__name__}): {exc}")
