"""Descriptive statistics, independent SQL aggregation, optional inference."""
import math
import sqlite3
import statistics as st
from collections import defaultdict
from contextlib import closing
from itertools import combinations
from prepare import key_of, buckets, quartiles
from sources import quote, require, known, select, schema, connect, local


def corr(x, y):
    if len(x) < 2 or len(set(x)) < 2 or len(set(y)) < 2:
        return None
    return st.correlation(x, y)


def ranks(x):
    ties = defaultdict(list)
    for i in sorted(range(len(x)), key=x.__getitem__):
        ties[x[i]].append(i)
    out = [None] * len(x)
    start = 1
    for indices in ties.values():
        for j in indices:
            out[j] = start + (len(indices) - 1) / 2
        start += len(indices)
    return out


def describe(p, rows, quality):
    by, metrics = p["by"], p["metrics"]
    stats, pairs, members = [], [], {}
    scopes = [([], {(): rows})]
    if by:
        scopes.append((by, buckets([r for r in rows if None not in key_of(r, by)], by)))
    flags = {(f["metric"], i) for f in quality["fences"] for i in f["records"]}
    for keys, groups in scopes:
        for g, chunk in groups.items():
            group = dict(zip(keys, g))
            for c in metrics:
                ids = [r["_record"] for r in chunk if r[c] is not None]
                a = [r[c] for r in chunk if r[c] is not None]
                n, sid = len(a), f"S{len(stats)+1}"
                members[sid] = ids
                trimmed = [v for i, v in zip(ids, a) if (c, i) not in flags]
                q1, med, q3 = quartiles(a) if n else (None, None, None)
                sd = st.stdev(a) if n > 1 else None
                stats.append(dict(id=sid, group=group, metric=c, unit=p["fields"][c].get("unit"),
                                  rows=len(chunk), n=n, null=len(chunk)-n, sum=math.fsum(a) if n else None,
                                  mean=st.mean(a) if n else None, sd=sd, se=sd/math.sqrt(n) if n > 1 else None,
                                  min=min(a, default=None), q1=q1, median=med, q3=q3, max=max(a, default=None),
                                  flagged=n-len(trimmed),
                                  mean_without_flags=st.mean(trimmed) if 0 < len(trimmed) < n else None))
            for x, y in p.get("pairs", []):
                valid = [r for r in chunk if r[x] is not None and r[y] is not None]
                pid = f"P{len(pairs)+1}"
                members[pid] = [r["_record"] for r in valid]
                a, b = [r[x] for r in valid], [r[y] for r in valid]
                estimate = corr(a, b)
                pairs.append(dict(id=pid, group=group, x=x, y=y, n=len(a), omitted=len(chunk)-len(a),
                                  pearson=estimate, spearman=corr(ranks(a), ranks(b)),
                                  status="ok" if estimate is not None else "constant_or_insufficient"))
    return stats, pairs, members


def sql_check(db, rows, p, stats):
    names = ["_record", *p["fields"]]
    db.execute("CREATE TABLE clean (" + ", ".join(map(quote, names)) + ")")
    db.executemany("INSERT INTO clean VALUES (" + ",".join("?" for _ in names) + ")",
                   [key_of(r, names) for r in rows])
    db.commit()
    db.execute("PRAGMA query_only=ON")
    checks = []
    for s in stats:
        col = quote(s["metric"])
        where = " AND ".join(quote(k) + " IS ?" for k in s["group"])
        sql = (f"SELECT COUNT(*), COUNT({col}), SUM(1.0*{col}), AVG({col}), MIN({col}), MAX({col}) "
               "FROM clean" + (f" WHERE {where}" if where else ""))
        params = list(s["group"].values())
        vals = db.execute(sql, params).fetchone()
        checks.append(dict(id=s["id"], sql=sql, params=params, values=vals))
        for name, val in zip(("rows", "n", "sum", "mean", "min", "max"), vals):
            py = s[name]
            ok = py == val or (py is not None and val is not None and
                               math.isclose(py, val, rel_tol=1e-10, abs_tol=1e-12))
            require(ok, f"SQL disagreement at {s['id']} {name}: {py} vs {val}")
    return checks


def query(root, item, clean):
    known(item, "path name sql params allow_null allow_empty", "query")
    def execute(db):
        cols, rows = select(db, item["sql"], item.get("params", []))
        for row in rows:
            for v in row:
                require(not isinstance(v, bytes) and (not isinstance(v, float) or math.isfinite(v)),
                        "invalid query result; inspect blob or nonfinite number")
        nulls = {c: sum(row[i] is None for row in rows) for i,c in enumerate(cols)}
        return dict(status="ok" if rows else "empty", columns=cols, n=len(rows), nulls=nulls,
                    rows=[dict(zip(cols, r)) for r in rows])
    if item["path"] == "@clean":
        return execute(clean)
    path = local(root, item["path"])
    info = schema(path)
    with closing(connect(path)) as db:
        return dict(schema=info, **execute(db))


def finite(x):
    return float(x) if math.isfinite(float(x)) else None


def holm(rows, family_size=None):
    ordered = sorted((r for r in rows if r.get("p") is not None), key=lambda r: r["p"])
    adj = 0
    for i, row in enumerate(ordered):
        adj = max(adj, min(1., row["p"] * ((family_size or len(rows))-i)))
        row["p_holm"] = adj


def inference(p, stats, members, rows):
    """Only on explicit request. Descriptive work does not import SciPy."""
    jobs = p.get("tests", [])
    if not jobs:
        return []
    from scipy import stats as ss
    require(p.get("independence") and p["by"], "tests need design rationale and grouping")
    lookup = {r["_record"]: r for r in rows}
    answers = []
    for job in jobs:
        known(job, "metric method pairwise", "test")
        c, kind = job["metric"], job["method"]
        require(c in p["metrics"] and kind in {"welch", "anova", "kruskal"}, "invalid test")
        group_stats = [s for s in stats if s["metric"] == c and s["group"]]
        samples = [[lookup[i][c] for i in members[s["id"]]] for s in group_stats]
        ids = [s["id"] for s in group_stats]
        ns = list(map(len, samples))
        result = dict(metric=c, method=kind, groups=ids, ns=ns, design=p["independence"])
        answers.append(result)
        require(len(ns) >= 2 and min(ns) >= 2, f"{c}: need at least two groups, n>=2 each")
        require(all(s["sd"] > 0 for s in group_stats), f"{c}: constant group, review test")
        result["shapiro_p"] = [finite(ss.shapiro(a).pvalue) if 3 <= len(a) <= 5000 else None
                               for a in samples]
        result["brown_forsythe_p"] = finite(ss.levene(*samples, center="median").pvalue) if min(ns) >= 3 else None

        def contrast(i, j):
            a, b = samples[i], samples[j]
            test = ss.ttest_ind(a, b, equal_var=False, alternative="two-sided")
            ci = test.confidence_interval(.95)
            return dict(first=ids[i], second=ids[j], difference=st.mean(a)-st.mean(b),
                        t=finite(test.statistic), df=finite(test.df), p=finite(test.pvalue),
                        ci95_unadjusted=[finite(ci.low), finite(ci.high)])
        if kind == "welch" and len(ns) == 2:
            result.update(contrast(0, 1))
        elif kind == "kruskal":
            h, prob = ss.kruskal(*samples)
            result.update(H=finite(h), df=len(ns)-1, p=finite(prob),
                          epsilon2=(float(h)-len(ns)+1)/(sum(ns)-len(ns)))
        else:
            k = len(ns)
            result["df1"] = k - 1
            if kind == "anova":
                test = ss.f_oneway(*samples)
                result.update(F=finite(test.statistic), p=finite(test.pvalue))
                grand = st.mean([v for x in samples for v in x])
                result["df2"] = sum(ns) - k
                result["eta2"] = (sum(len(x)*(st.mean(x)-grand)**2 for x in samples) /
                                  sum((v-grand)**2 for x in samples for v in x))
            else:
                w = [len(x) / st.variance(x) for x in samples]
                sw = math.fsum(w)
                means = [st.mean(x) for x in samples]
                center = math.fsum(t*m for t,m in zip(w,means))/sw
                c = math.fsum((1-t/sw)**2/(n-1) for t,n in zip(w,ns))/(k*k-1)
                result["df2"] = 1/(3*c)
                between = math.fsum(t*(m-center)**2 for t,m in zip(w,means))/(k-1)
                result["F"] = between/(1+2*(k-2)*c)
                result["p"] = finite(ss.f.sf(result["F"],k-1,result["df2"]))
        require(result.get("p") is not None, f"{c}: invalid test output")
        if job.get("pairwise"):
            require(kind == "welch" and len(ns) > 2, "pairwise option is for 3+ group Welch")
            comp = [contrast(i, j) for i, j in combinations(range(len(ns)), 2)]
            holm(comp)
            result["pairwise_welch"] = comp
    holm(answers)
    return answers
