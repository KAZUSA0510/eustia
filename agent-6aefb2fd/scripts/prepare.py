"""Keep source records immutable and trace each decision back to a record ordinal."""
import math
import re
import statistics as st
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from sources import known, require, read_source

NUM = {"number", "integer"}
PATTERN = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")


def plan_fields(plan, columns):
    known(plan, "source fields metrics by required key dedup missing outliers pairs "
                "compare queries tests figure rationale independence evidence", "plan")
    fields = plan.get("fields", {})
    require(fields, "declare fields after reading the dictionary")
    orig = set()
    for name, f in fields.items():
        known(f, "from type unit note missing scale offset min max allowed map", name)
        require(name.strip() and name != "_record", f"reserved or empty field: {name}")
        src = f.get("from", name)
        require(src in columns, f"missing column {src!r}")
        require(src not in orig, f"column mapped twice: {src}")
        orig.add(src)
        require(f["type"] in NUM | {"category", "text", "id"}, f"{name}: declare type")
        if f["type"] not in NUM:
            require(not set(f).intersection({"min", "max", "scale", "offset"}), f"non-numeric bounds: {name}")
        require(f.get("scale", 1) != 0, f"{name}: zero scale")
        require(f.get("min", -math.inf) <= f.get("max", math.inf), f"{name}: min > max")
    for c in columns:
        if c not in orig:
            require(c not in fields and c != "_record", f"rename source {c} explicitly")
            fields[c] = dict(type="text", note="unmapped; preserved as text")
    require(len({k.casefold() for k in fields}) == len(fields), "case-insensitive name collision")
    numeric = [k for k, f in fields.items() if f["type"] in NUM]
    plan.setdefault("metrics", numeric)
    for key in ["by", "required", "key", "metrics"]:
        cols = plan.setdefault(key, [])
        require(isinstance(cols, list) and len(set(cols)) == len(cols) and set(cols) <= fields.keys(),
                f"{key}: expected list of distinct declared columns")
    require(plan["metrics"] and set(plan["metrics"]) <= set(numeric), "metrics must be numeric")
    require(not set(plan["metrics"]).intersection(plan["by"]), "group is not a response")
    for a, b in plan.get("pairs", []):
        require(a in numeric and b in numeric and a != b, f"invalid numeric pair {a}, {b}")
    mode = plan.setdefault("dedup", "keep")
    require(mode in {"keep", "exact", "key-first"}, "unknown dedup rule")
    require(mode != "key-first" or plan["key"], "key-first needs a key")
    require(plan.setdefault("outliers", "group") in ("group", "global", "off"), "invalid outlier scope")
    return fields


def convert(value, f, extra):
    if value is None:
        return None, "missing"
    s = str(value).strip()
    codes = {str(m).strip() for m in extra + f.get("missing", [])}
    if not s or s in codes:
        return None, "missing"
    # A numeric sentinel compares before unit conversion. Text IDs retain leading zeroes.
    if f["type"] in NUM and codes and PATTERN.fullmatch(s):
        if any(PATTERN.fullmatch(c) and Decimal(c)==Decimal(s) for c in codes):
            return None, "missing"
    s = f.get("map", {}).get(s, s)
    if f["type"] in NUM:
        if not PATTERN.fullmatch(str(s)):
            return None, "bad_type"
        try:
            n = Decimal(str(s)) * Decimal(str(f.get("scale", 1))) + Decimal(str(f.get("offset", 0)))
            if not math.isfinite(float(n)) or (n and not float(n)):
                return None, "bad_type"
            if f["type"] == "integer" and n != n.to_integral_value():
                return None, "bad_type"
            v = int(n) if f["type"] == "integer" else float(n)
        except (InvalidOperation, ValueError, OverflowError):
            return None, "bad_type"
        if not f.get("min", -math.inf) <= v <= f.get("max", math.inf):
            return None, "outside_domain"
    else:
        v = str(s)
    if "allowed" in f and v not in f["allowed"]:
        return None, "outside_domain"
    changed = (str(v) != str(value) or type(v) is not type(value))
    return v, "converted" if changed else "unchanged"


def key_of(row, cols):
    return tuple(row[c] for c in cols)


def buckets(rows, by):
    d = defaultdict(list)
    for r in rows:
        d[key_of(r, by)].append(r)
    return d


def quartiles(xs):
    a = sorted(xs)
    def at(p):
        i, f = divmod(p * (len(a) - 1), 1)
        k = int(i)
        return a[k] * (1 - f) + a[min(k + 1, len(a) - 1)] * f
    return at(.25), at(.5), at(.75)


def prep(plan, raw, meta):
    fields = plan_fields(plan, meta["columns"])
    by, key = plan["by"], plan["key"]
    events, kept, removed, typed = [], [], [], []
    seen_raw, seen_key, seen_typed, seen_obs = {}, {}, {}, {}
    counts = Counter()
    counts_by_col = {c: Counter() for c in fields}
    obs = [c for c, f in fields.items() if f["type"] != "id" and c not in key]

    def log(i, code, col=None, old=None, new=None, first=None):
        counts[code] += 1
        if col in fields:
            counts_by_col[col][code] += 1
        events.append(dict(record=i, rule=code, field=col, raw=old, value=new, first=first))

    for i, src in enumerate(raw, 1):
        r = {"_record": i}
        for c, f in fields.items():
            val = src[f.get("from", c)]
            r[c], code = convert(val, f, plan.get("missing", []))
            if code != "unchanged":
                log(i, code, c, val, r[c])
        typed.append(r)
        drop = []
        missing = [c for c in plan["required"] if r[c] is None]
        if missing:
            drop.append("required_null")
            log(i, "required_null", old=missing)
        rk = tuple((type(x).__name__, x) for x in src.values())
        if rk in seen_raw:
            log(i, "exact_repeat", first=seen_raw[rk])
            if plan["dedup"] == "exact":
                drop.append("exact_repeat")
        else:
            seen_raw[rk] = i
        for cols, seen, rule in [(list(fields), seen_typed, "typed_repeat"), (obs, seen_obs, "measurement_repeat")]:
            kt = key_of(r, cols)
            if not kt or None in kt:
                continue
            if kt in seen:
                log(i, rule, first=seen[kt])
            else:
                seen[kt] = i
        if key:
            k = key_of(r, key)
            if None in k:
                log(i, "missing_key", old=k)
            elif k in seen_key:
                j, other = seen_key[k]
                why = "key_repeat" if other == rk else "key_conflict"
                log(i, why, old=k, first=j)
                if plan["dedup"] == "key-first":
                    drop.append(why)
            else:
                seen_key[k] = (i, rk)
        if drop:
            removed.append(dict(record=i, reasons=drop))
        else:
            kept.append(r)
    require(len(kept) + len(removed) == len(raw), "row conservation failed")
    profile = {}
    for c, f in fields.items():
        def describe(rows):
            a = [r[c] for r in rows if r[c] is not None]
            d = dict(n=len(a), null=len(rows) - len(a), distinct=len(set(a)))
            if a and f["type"] in NUM:
                d.update(min=min(a), max=max(a), mean=st.mean(a), median=st.median(a))
            if f["type"] == "category":
                d["frequencies"] = dict(Counter(a))
            return d
        profile[c] = dict(before_row_rules=describe(typed), clean=describe(kept),
                          changes=counts_by_col[c])
    grouped = [r for r in kept if None not in key_of(r, by)]
    groupless = [r["_record"] for r in kept if None in key_of(r, by)]
    for i in groupless:
        log(i, "missing_group")
    fences = []
    if plan["outliers"] != "off":
        scope = by if plan["outliers"] == "group" else []
        for g, rows in buckets(grouped if scope else kept, scope).items():
            for c in plan["metrics"]:
                valid = [r for r in rows if r[c] is not None]
                rec = dict(group=dict(zip(scope, g)), metric=c, n=len(valid), records=[])
                fences.append(rec)
                if len(valid) < 4:
                    rec["status"] = "insufficient_n"
                    continue
                q1, _, q3 = quartiles([r[c] for r in valid])
                d = 1.5 * (q3 - q1)
                lo, hi = q1 - d, q3 + d
                rec.update(lower=lo, upper=hi, q1=q1, q3=q3,
                           status="zero_iqr_review" if not d else "screened")
                for r in valid:
                    if r[c] < lo or r[c] > hi:
                        rec["records"].append(r["_record"])
                        log(r["_record"], "outside_fence", c, raw[r["_record"]-1][fields[c].get("from", c)], r[c])
    return kept, dict(input=len(raw), retained=len(kept), excluded=len(removed),
                      group_eligible=len(grouped), missing_group=groupless,
                      counts=counts, profile=profile, exclusions=removed, fences=fences), events


def compare(root, spec, raw, plan):
    """Reconcile raw projections as multisets. Never let invalid tokens collapse to null."""
    known(spec, "source columns digits", "compare")
    other, meta = read_source(root, spec["source"])
    mapping = spec["columns"]
    require(mapping and len(set(mapping.values())) == len(mapping), "need one-to-one comparison columns")
    digits = spec.get("digits")
    require(digits is None or isinstance(digits, int) and 0 <= digits <= 15, "invalid rounding digits")
    def index(rows, source):
        result = defaultdict(list)
        for i, row in enumerate(rows, 1):
            vals = []
            for k, target in mapping.items():
                f = plan["fields"][k]
                v = row[f.get("from", k) if source else target]
                if v is None or v == "":
                    val = ("null",)
                elif f["type"] in NUM and PATTERN.fullmatch(str(v).strip()):
                    d = Decimal(str(v).strip())
                    val = ("n", round(d, digits) if digits is not None else d)
                else:
                    val = ("text", str(v))
                vals.append(val)
            result[tuple(vals)].append(i)
        return result
    a, b = index(raw, True), index(other, False)
    def subtract(x, y):
        return sorted(i for k, ids in x.items() for i in ids[len(y.get(k, ())):])
    left, right = subtract(a, b), subtract(b, a)
    raw_columns = {plan["fields"][k].get("from", k):v for k, v in mapping.items()}
    # For identical rows the pairing within a tie is bookkeeping, not proof of identity.
    pairs = sorted([i,j] for k,ids in a.items() for i,j in zip(ids,b.get(k,())))
    require(len(pairs)+len(left)==len(raw) and len(pairs)+len(right)==len(other),
            "comparison row accounting failed")
    return dict(status="mismatch" if left or right else "matched", reference=meta,
                stage="raw_before_unit_conversion", raw_columns=raw_columns, record_pairs=pairs,
                columns=mapping, digits=digits, base_n=len(raw), reference_n=len(other),
                matched=len(raw)-len(left), base_only=left, reference_only=right,
                base_examples=[raw[i-1] for i in left[:5]], reference_examples=[other[i-1] for i in right[:5]])
