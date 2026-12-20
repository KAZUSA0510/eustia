"""Join the case, a separate expected-file ledger, the built files and actual result by ID."""
import re
from svgkit import need

FIELD = {"svg":("svg","svg_path","svg_file","editable_svg","editable_svg_path"),
         "png":("png","png_path","png_file","preview","preview_png","preview_path","preview_png_path")}


def identity(row, key=None):
    if not isinstance(row, dict):
        return row
    if key:
        return row.get(key)
    return row.get("figure_id", row.get("id"))


def index(rows, label, key=None):
    result = {}
    for row in rows:
        fid = identity(row, key)
        need(type(fid) in (str, int) and str(fid).strip(), f"{label}: missing figure id")
        need(fid not in result, f"{label}: duplicate figure id {fid}")
        result[fid] = row
    return result


def same_ids(left, right, label):
    a, b = set(left), set(right)
    need(a == b, f"{label}: unknown figure ids {list(a-b)}, missing figure ids {list(b-a)}")


def from_case(case):
    contract = case.get("output_contract", {})
    if isinstance(contract, dict):
        for key in ("required_figure_ids","output_figure_ids","required_figures"):
            rows = contract.get(key)
            if isinstance(rows,list) and all(identity(r) is not None for r in rows):
                return index(rows, "output_contract")
    rows = case.get("figures")
    if isinstance(rows, list) and rows and all(isinstance(r,dict) and identity(r) is not None for r in rows):
        roles = ("reference","reference_only","example","style_reference","source_only","input_only")
        keep = [r for r in rows if r.get("role") not in roles and r.get("deliver",True) and r.get("required",True)]
        # Input paths and node counts may describe the *old* figure.
        return index([identity(r) for r in keep], "case.figures")
    return None


def delivered_rows(obj, id_key):
    if isinstance(obj, dict):
        rows = []
        for fid, row in obj.items():
            if not isinstance(row,dict):
                return None
            old = identity(row, id_key)
            need(old is None or old == fid, f"figure key {fid} disagrees with embedded id {old}")
            rows.append(dict(row, **{id_key or "id":fid}))
        return rows
    return obj if isinstance(obj,list) else None


def check(case, result, record, ledger, locate, notes):
    """The optional ledger models explicit aliases, result keys and contracted subsets."""
    built = index(record["figures"], "build") if record else {}
    opts = ledger or {}
    where = opts.get("result_key","figures")
    key = opts.get("id_key")
    data = result
    for part in where.split("."):
        data = data.get(part) if isinstance(data,dict) else None
    rows = delivered_rows(data,key)
    if not ledger and (rows is None or (rows and not any(isinstance(r,dict) and identity(r) is not None for r in rows))):
        if data is not None:
            notes.add("no keyed figure rows recognized, verify per-figure delivery manually or supply --ledger")
        return
    need(rows is not None, f"missing figure inventory {where}")
    need(all(isinstance(r,dict) for r in rows), f"{where} requires keyed figure rows")
    listed = index(rows, where, key)
    expected = index(opts["figures"], "ledger") if ledger else from_case(case)
    if expected is None:
        if not record:
            notes.add("no independent expected figure list, check id set and path pairs or supply --ledger")
            return
        expected = built
    if record:
        if ledger and opts.get("subset") is True:
            need(set(expected).issubset(built), "ledger includes a figure not built")
        else:
            same_ids(built,expected,"build vs input")
    mapping = {}
    for fid, row in expected.items():
        dest = row.get("result_id",fid) if ledger and isinstance(row,dict) else fid
        need(dest not in mapping, "ambiguous result alias " + str(dest))
        mapping[dest] = fid
    same_ids(listed,mapping,where)
    used = {}
    for alias, row in listed.items():
        fid = mapping[alias]
        want = expected[fid] if isinstance(expected[fid],dict) else {}
        source = built.get(fid,{})
        for kind, defaults in FIELD.items():
            names = [opts[kind+"_key"]] if kind+"_key" in opts else defaults
            paths = [row[k] for k in names if k in row and isinstance(row[k],str)]
            targets = [item[kind] for item in (want,source) if item.get(kind)]
            if targets and (kind in want or any(any(k in r for k in names) for r in rows)):
                need(paths, f"{where} {alias}: missing {kind} reference")
            for name in paths:
                need(re.search(r"\."+kind+"$",name,re.I), f"{where} {alias}: expected {kind}, got {name}")
                actual = locate(name)
                need(actual not in used or used[actual] == fid, f"{alias}: shared figure file {name}")
                used[actual] = fid
                for target in targets:
                    need(actual == locate(target), f"{where} {alias} points to another figure's {kind}: {name} vs {target}")
            if targets:
                need(len({locate(t) for t in targets}) == 1, f"input/build {kind} mismatch {alias}")
        if ledger and "node_count" in want:
            need(row.get("node_count") == want["node_count"], f"{alias} node_count differs from ledger")
        elif "node_count" in row and source and row["node_count"] != source.get("node_count"):
            notes.add(f"check {fid} total node count vs. explicitly mapped slots")
    if opts.get("config_key"):
        k = opts["config_key"]
        need(k in result and locate(result[k]) == locate(opts["config"]), "wrong configuration path")
