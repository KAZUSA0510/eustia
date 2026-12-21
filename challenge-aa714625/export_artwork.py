"""Offline artwork export. Run once per trusted make_figure script."""
import sys
sys.dont_write_bytecode = True
import json
import os
from pathlib import Path
import importlib.util
import warnings
import tempfile
import matplotlib
matplotlib.use("Agg", force=True)
from matplotlib.figure import Figure
from plate import export
from inspect_art import preflight


def load_figure(script):
    origin = Path.cwd()
    sys.path.insert(0, str(script.parent))
    try:
        os.chdir(script.parent)
        spec = importlib.util.spec_from_file_location("_artwork_source", script)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        fig = mod.make_figure()
        if not isinstance(fig, Figure):
            raise TypeError("make_figure() must return a matplotlib Figure")
        return fig
    finally:
        os.chdir(origin)
        sys.path.pop(0)


def main(requirements, script, output):
    req = json.loads(Path(requirements).read_text(encoding="utf-8-sig"))
    for key in ("fonts", "compression", "min_line_width_pt"):
        req.setdefault(key, None)
    name = req["file_name"]
    if not name or "/" in name or "\\" in name or name in (".", "..", "preflight.json", "result.json"):
        raise ValueError("file_name must be a single artwork filename")
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp, warnings.catch_warnings(record=True) as caught:
        fig = load_figure(Path(script).resolve())
        path = Path(tmp)/name
        export(fig, req, path)
        details = {}
        report = preflight(path, req, details)
        notes = list(dict.fromkeys(str(w.message) for w in caught if 'glyph' in str(w.message).lower()))
        if details["ink"] in ("uniform", "check_edges"):
            notes.append("Inspect page for blank output or ink at its edges")
        result = {"status":"success" if report["all_pass"] and not notes else "needs_review",
                  "files":[name, "preflight.json"], "all_pass":report["all_pass"],
                  "inspection":details, "warnings":notes}
        for key, data in [("preflight.json", report), ("result.json", result)]:
            (path.parent/key).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n",
                                         encoding="utf-8")
        for file in [name, "preflight.json", "result.json"]:
            os.replace(path.parent/file, output/file)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("usage: python export_artwork.py requirements.json plot.py output_directory")
    main(*sys.argv[1:])
