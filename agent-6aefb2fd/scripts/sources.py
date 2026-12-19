"""Small, strict readers. All source paths are relative to the input root."""
import csv
import hashlib
import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path

VERSION = "1.0.1"
DB_EXT = {".sqlite", ".db", ".sqlite3", ".db3"}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def known(obj, names, where):
    require(isinstance(obj, dict), f"{where} must be an object")
    extra = set(obj) - set(names.split())
    require(not extra, f"{where}: unknown options {sorted(extra)}")


def unique_object(items):
    require(len(dict(items)) == len(items), "duplicate JSON keys")
    return dict(items)


def bad_number(value):
    raise ValueError(f"nonfinite JSON number: {value}")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"),
                      object_pairs_hook=unique_object, parse_constant=bad_number)


def dump(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(data + "\n", encoding="utf-8")
    tmp.replace(path)


def table(path, cols, rows):
    with Path(path).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def local(root, name):
    p = (root / name).resolve()
    require(not Path(name).is_absolute() and p.is_relative_to(root.resolve()),
            f"path outside root: {name}")
    if not p.is_file():
        raise FileNotFoundError(name)
    return p


def pointer(obj, path):
    if path in ("", "#"):
        return obj
    if path.startswith("#"):
        path = path[1:]
    require(path.startswith("/"), f"expected JSON pointer: {path}")
    for bit in path[1:].split("/"):
        key = bit.replace("~1", "/").replace("~0", "~")
        obj = obj[int(key)] if isinstance(obj, list) else obj[key]
    return obj


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def connect(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def schema(path):
    with closing(connect(path)) as db:
        result = {}
        for name, kind in db.execute("SELECT name,type FROM sqlite_master "
                                     "WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            cols = [dict(name=r[1], type=r[2], notnull=r[3], pk=r[5])
                    for r in db.execute(f"PRAGMA table_info({quote(name)})")]
            result[name] = dict(kind=kind, columns=cols)
            if kind == "table":
                result[name]["rows"] = db.execute(f"SELECT COUNT(*) FROM {quote(name)}").fetchone()[0]
                result[name]["foreign_keys"] = db.execute(f"PRAGMA foreign_key_list({quote(name)})").fetchall()
        return result


def select(db, sql, params=()):
    require(sql.lstrip().split(None, 1)[0].upper() in {"SELECT", "WITH"},
            "use a single SELECT or WITH ... SELECT")
    cur = db.execute(sql, params)
    require(cur.description, "expected result columns")
    cols = [d[0] for d in cur.description]
    require(len(set(cols)) == len(cols), "alias duplicate query columns")
    return cols, cur.fetchall()


def objects(cols, values):
    require(cols and all(isinstance(s, str) and s.strip() for s in cols), "missing header")
    require(len(set(cols)) == len(cols), "duplicate headers")
    rows = []
    for i, v in enumerate(values, 1):
        require(len(v) == len(cols), f"data record {i}: width {len(v)} vs {len(cols)}")
        for a in v:
            require(a is None or isinstance(a, (int, float, str, bool)), f"non-scalar at record {i}")
            require(not isinstance(a, float) or math.isfinite(a), f"nonfinite at record {i}")
        rows.append(dict(zip(cols, v)))
    require(rows, "empty data table")
    return rows


def read_source(root, spec):
    known(spec, "path format encoding delimiter headers sheet pointer table sql params", "source")
    p = local(root, spec["path"])
    ext = "." + spec.get("format", p.suffix.lstrip(".")).lower()
    headers = spec.get("headers")
    meta = dict(spec=spec, sha256=digest(p), bytes=p.stat().st_size)
    if ext in DB_EXT:
        require(bool(spec.get("table")) != bool(spec.get("sql")), "choose one SQLite table or sql")
        meta["schema"] = schema(p)
        sql = spec.get("sql") or "SELECT * FROM " + quote(spec["table"])
        meta["executed_sql"] = sql
        with closing(connect(p)) as db:
            cols, data = select(db, sql, spec.get("params", []))
    elif ext in {".json", ".jsonl", ".ndjson"}:
        if ext == ".json":
            arr = pointer(read_json(p), spec.get("pointer", ""))
        else:
            arr = [json.loads(s, object_pairs_hook=unique_object, parse_constant=bad_number)
                   for s in p.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
        require(isinstance(arr, list) and arr, "expected nonempty records array at pointer")
        if isinstance(arr[0], dict):
            cols = list(arr[0])
            require(all(isinstance(r, dict) and set(r) == set(cols) for r in arr),
                    "inconsistent JSON columns; resolve missing fields explicitly")
            data = [[r[c] for c in cols] for r in arr]
        else:
            require(headers and all(isinstance(r, list) for r in arr), "supply headers for JSON arrays")
            cols, data = headers, arr
    else:
        if ext == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(p, read_only=True, data_only=False)
            try:
                ws = wb[spec["sheet"]] if "sheet" in spec else wb.active
                meta["sheet"] = ws.title
                data = []
                for r in ws:
                    require(all(c.data_type not in {"f", "e"} for c in r),
                            "formula/error cell; verify cached values in a separate adapter")
                    data.append([c.value.isoformat() if hasattr(c.value, "isoformat") else c.value for c in r])
            finally:
                wb.close()
        else:
            require(ext in {".csv", ".tsv", ".txt", ".data"}, f"unsupported type: {ext}")
            sep = spec.get("delimiter", "\t" if ext == ".tsv" else ",")
            enc = spec.get("encoding", "utf-8-sig")
            meta.update(delimiter=sep, encoding=enc)
            with p.open("r", encoding=enc, newline="") as f:
                raw = list(csv.reader(f, delimiter=sep, strict=True))
            meta["empty_records"] = [i for i, r in enumerate(raw, 1) if not r]
            data = [r for r in raw if r]
        require(data, "empty file")
        cols = headers if headers else data.pop(0)
    rows = objects(cols, data)
    meta.update(columns=cols, records=len(rows))
    return rows, meta


def inspect(root):
    info = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file() or not p.resolve().is_relative_to(root.resolve()):
            continue
        name = p.relative_to(root).as_posix()
        row = info[name] = {}
        try:
            row.update(bytes=p.stat().st_size, sha256=digest(p))
            ext = p.suffix.lower()
            if ext in DB_EXT:
                row["schema"] = schema(p)
            elif ext == ".json":
                obj = read_json(p)
                if isinstance(obj, dict):
                    row["keys"] = list(obj)
                    if p.name == "case.json":
                        row.update(case_id=obj.get("case_id"), output_contract=obj.get("output_contract"))
                elif isinstance(obj, list):
                    row.update(length=len(obj), first=str(obj[:1])[:400])
            elif ext in {".csv", ".tsv", ".txt", ".data", ".md", ".jsonl", ".yaml", ".yml"}:
                with p.open(encoding="utf-8-sig") as f:
                    row["preview"] = f.read(900 if ext == ".md" else 400)
            elif ext == ".xlsx":
                import openpyxl
                book = openpyxl.load_workbook(p, read_only=True)
                row["sheets"] = {w.title: [w.max_row, w.max_column] for w in book}
                book.close()
        except Exception as e:
            row["error"] = f"{type(e).__name__}: {e}"
    return info
