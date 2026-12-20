"""Read back actual outputs, validate common explicit contracts and optional build hashes."""
import argparse
import json
from pathlib import Path
import re
import sys

from delivery import check as check_figures
from render import png_check
from svgkit import has_art, js, need, outpath, parse_svg, read_json, sha, tag, text_list, view

TYPES = {"string": (str,), "array": (list,), "object": (dict,), "integer": (int,),
         "number": (int, float), "boolean": (bool,), "null": (type(None),)}
EXT = re.compile(r"\.(svg|png|jpg|jpeg|pdf|json|csv|txt|md|yaml|yml|zip)$", re.I)
KEYS = ("required", "required_fields", "required_keys", "required_result_fields",
        "result_required_fields", "required_result_keys", "result_json_required_fields",
        "required_result_json_fields", "result_json_required_keys")


def fields(value):
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                yield item
            elif isinstance(item, dict) and item.get("required", True):
                key = item.get("name") or item.get("key") or item.get("field")
                if isinstance(key, str):
                    yield key
    elif isinstance(value, dict):
        for key, v in value.items():
            if not isinstance(v, dict) or v.get("required", True):
                yield key


def basic(value, rule, place, notes):
    if not isinstance(rule, dict):
        return
    kind = rule.get("type")
    if isinstance(kind, str) and kind in TYPES:
        need(type(value) in TYPES[kind], f"{place} needs type {kind}")
    if "enum" in rule:
        need(value in rule["enum"], f"{place} value not in enum")
    if "const" in rule:
        need(value == rule["const"], f"{place} differs from const")
    if isinstance(value, dict):
        for k in fields(rule.get("required")):
            need(k in value, f"missing {place}.{k}")
        props = rule.get("properties", {})
        for k, v in value.items():
            if k in props:
                basic(v, props[k], place + "." + k, notes)
            elif rule.get("additionalProperties") is False and "patternProperties" not in rule:
                raise ValueError(f"unexpected {place}.{k}")
    if isinstance(value, list):
        need(rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", float("inf")),
             f"wrong list length {place}")
        if isinstance(rule.get("items"), dict):
            for i, child in enumerate(value):
                basic(child, rule["items"], f"{place}[{i}]", notes)
    for token in ("oneOf", "allOf", "anyOf", "pattern", "if", "contains", "$ref", "not", "minimum",
                  "maximum", "minLength", "maxLength", "format", "uniqueItems", "patternProperties"):
        if token in rule:
            notes.add("manually verify schema feature " + token)


def validate_schema(value, schema, notes):
    if not isinstance(schema, dict) or not any(k in schema for k in ("properties","$schema","allOf","oneOf","anyOf","$ref")):
        return
    def offline(obj):
        if isinstance(obj, list):
            return all(offline(v) for v in obj)
        if isinstance(obj, dict):
            return all((k not in ("$ref", "$dynamicRef") or str(v).startswith("#")) and offline(v)
                       for k, v in obj.items())
        return True
    try:
        import jsonschema
        if not offline(schema):
            notes.add("external schema references not fetched")
        else:
            jsonschema.validate(value, schema)
            return
    except ImportError:
        notes.add("jsonschema unavailable; only basic schema checks")
    except Exception as exc:
        if exc.__class__.__name__ == "ValidationError":
            raise ValueError(f"schema: {exc.message[:350]} at {list(exc.path)}") from exc
        notes.add("nonstandard schema; apply the case descriptions manually")
    basic(value, schema, "result", notes)


def names(data):
    if isinstance(data, str):
        if EXT.search(data) and not re.search(r"[{}*<>?|]", data):
            yield data
    elif isinstance(data, list):
        for v in data:
            yield from names(v)
    elif isinstance(data, dict):
        if data.get("required") is False:
            return
        for k in ("path", "filename", "file", "relative_path", "name"):
            if isinstance(data.get(k), str) and EXT.search(data[k]):
                yield from names(data[k])
                return
        for k, v in data.items():
            if EXT.search(k) and not (isinstance(v, dict) and v.get("required") is False):
                yield from names(k)
            elif isinstance(v, (str, list, dict)) and k not in ("example", "description", "pattern", "notes"):
                yield from names(v)


def explicit_contract(contract, result, required, files, notes):
    if not isinstance(contract, dict):
        notes.add("contract is not a dictionary; compare manually")
        return
    sections = [contract]
    for key in ("result", "result.json", "result_json", "result_schema", "result_json_schema", "schema"):
        if isinstance(contract.get(key), dict):
            section = contract[key]
            sections.append(section)
            if isinstance(section.get("schema"), dict):
                sections.append(section["schema"])
    for section in sections:
        for token in KEYS:
            for name in fields(section.get(token)):
                if section is contract and token == "required" and EXT.search(name) and not re.search(r"\[|^\$\.|^result\.", name):
                    files.add(name)
                else:
                    required.add(name)
        if section is contract and not any(k in section for k in ("$schema", "properties", "type")):
            continue
        validate_schema(result, section, notes)
    for token in ("required_files", "required_outputs", "output_files", "files", "required_artifacts"):
        files.update(names(contract.get(token)))
    if not required:
        notes.add("no named result fields recognized beyond case_id; read output_contract")


def locate(root, name):
    name = name.replace("\\", "/")
    if name.startswith("/app/output/"):
        name = name[len("/app/output/"):]
    if Path(name).is_absolute():
        path = Path(name).resolve()
        need(root in path.parents, f"file outside output: {name}")
    else:
        path = outpath(root, name)
    need(path.is_file() and path.stat().st_size > 0, "missing/empty file: " + str(path))
    return path


def result_paths(obj, folder, where="result", field="", seen=None):
    """Check explicit delivery references, ignoring input identities and free prose."""
    if seen is None:
        seen = {}
    if isinstance(obj, dict):
        for key, value in obj.items():
            key_low = key.lower().replace("-", "_")
            if re.search(r"(^|_)(?:input|source|original|provided|reference|asset|model|prompt|evidence|log)s?(_|$)",key_low):
                if not re.search(r"(?:map|mapping|config|manifest)(?:_path|_file)?$",key_low):
                    continue
            result_paths(value, folder, where+"."+key, key_low, seen)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            result_paths(v, folder, f"{where}[{i}]", field, seen)
    elif isinstance(obj, str):
        kind = re.search(r"(?:^|_)(svg|png|pdf|jpe?g)(?:s|_files?|_paths?)?$",field)
        pathish = re.search(r"(?:^|_)(?:file|path|preview|map|mapping|config|manifest|library|output|artifact|figure|image)s?$", field)
        if not kind and not (pathish and EXT.search(obj) and "\n" not in obj):
            return seen
        if obj.startswith(("data:", "<svg", "<?xml")):
            return seen
        if kind:
            token = kind[1].replace("jpeg","jpg")
            need(Path(obj).suffix.lower().lstrip(".").replace("jpeg","jpg")==token,
                 f"{where}: expected .{kind[1]} file, got {obj[:100]}")
        path = locate(folder,obj)
        seen[where] = path.relative_to(folder).as_posix()
    return seen


def check_field(result, field):
    """Support literal keys and simple contract paths, e.g. figures[].svg or data.items[0].id."""
    if field in result:
        return
    value = field.removeprefix("$.")
    if value.startswith("result.json."):
        value = value[len("result.json."):]
    if value.startswith("result.") and "result" not in result:
        value = value[len("result."):]
    level = [(result,"result")]
    for token in value.split("."):
        m = re.fullmatch(r"([^\[\]]+)(?:\[(\d*|\*)\])?", token)
        need(m is not None, f"unsupported field expression {field}, verify contract manually")
        name, how = m.groups()
        children = []
        for item, loc in level:
            path = loc+"."+name
            need(isinstance(item,dict) and name in item, f"missing {path} required by {field}")
            obj = item[name]
            if how is None:
                children.append((obj,path))
            else:
                need(isinstance(obj,list), f"{path} needs array")
                if how in ("", "*"):
                    children.extend((v,f"{path}[{i}]") for i,v in enumerate(obj))
                else:
                    i = int(how)
                    need(i<len(obj), f"missing {path}[{i}]")
                    children.append((obj[i],f"{path}[{i}]"))
        level = children


def run(case_path, out, report=None, keys=(), must=(), ledger=None):
    root = Path(out).resolve()
    case = read_json(case_path)
    result = read_json(locate(root, "result.json"))
    need(isinstance(result, dict) and "case_id" in result and type(case["case_id"]) is type(result["case_id"])
         and case["case_id"] == result["case_id"], "case_id missing, changed value or type")
    required, files, notes = set(keys), set(must), set()
    explicit_contract(case.get("output_contract"), result, required, files, notes)
    for field in sorted(required):
        check_field(result, field)
    for name in sorted(files):
        locate(root, name)
    referenced = result_paths(result, root)
    record = None
    if report:
        record = read_json(report)
        for name, digest in record["files"].items():
            need(sha(locate(root, name).read_bytes()) == digest, f"changed after build: {name}")
        notes.update(record["warnings"])
    expected = read_json(ledger) if ledger else None
    check_figures(case, result, record, expected, lambda name:locate(root,name), notes)
    seen = {}
    for path in sorted(root.rglob("*")):
        need(not path.is_symlink(), "remove output symlink: " + str(path))
        if not path.is_file():
            continue
        short = path.relative_to(root).as_posix()
        raw = path.read_bytes()
        need(raw, "empty output " + short)
        seen[short] = {"bytes": len(raw)}
        suffix = path.suffix.lower()
        if suffix == ".svg":
            svg = parse_svg(raw)
            labels = text_list(svg)
            modes = [tag(e) for e in svg.iter()]
            need(has_art(svg) or "style" in modes, "empty SVG " + short)
            if not labels:
                notes.add(short + " has no native text. Verify expected labels/editability")
            seen[short].update(viewBox=view(svg), text_count=len(labels), image_count=modes.count("image"))
        elif suffix == ".png":
            seen[short].update(png_check(raw))
        elif suffix == ".json":
            read_json(path)
    return {"case_id": case["case_id"], "required_keys_checked": sorted(required | {"case_id"}),
            "files": seen, "output_references_checked": referenced, "review": sorted(notes),
            "scope": "explicit fields, paths and supported formats only. Reconcile exact contract, meanings and appearance."}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("case", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--report")
    p.add_argument("--ledger", help="independent figure ids and required paths, including aliases")
    p.add_argument("--key", action="append", default=[])
    p.add_argument("--file", action="append", default=[])
    a = p.parse_args()
    try:
        print(js(run(a.case, a.out, a.report, a.key, a.file, a.ledger)).decode())
    except Exception as exc:
        sys.exit(f"Check failed ({type(exc).__name__}): {exc}")
