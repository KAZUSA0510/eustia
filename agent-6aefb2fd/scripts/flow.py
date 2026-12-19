"""Run from the installed skill or from the copied audit/code directory."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import platform
import shutil
import sqlite3
import sys
import tempfile
import time
import warnings

from sources import VERSION, DB_EXT, read_json, dump, inspect, read_source, local, digest, table, require
from prepare import prep, compare
from analysis_core import describe, sql_check, query, inference, holm
from figures import render, preview
from report import render_report

CODE = ("flow.py", "sources.py", "prepare.py", "analysis_core.py", "figures.py", "report.py", "deliver.py")


def problem(stage, exc):
    reason = ("missing_material" if isinstance(exc, FileNotFoundError) else
              "missing_dependency" if isinstance(exc, ImportError) else
              "permission_denied" if isinstance(exc, PermissionError) else
              "invalid_encoding" if isinstance(exc, UnicodeError) else
              "query_error" if isinstance(exc, sqlite3.Error) else
              "undetermined" if isinstance(exc, (ValueError, KeyError)) else "execution_error")
    return dict(stage=stage, category=reason, detail=f"{type(exc).__name__}: {exc}")


def snapshot(root, dest, p):
    names = {"case.json", "task.md", p["source"]["path"], *p.get("evidence", [])}
    names.update(c["source"]["path"] for c in p.get("compare", []))
    names.update(q["path"] for q in p.get("queries", []) if q["path"] != "@clean")
    files = {}
    for name in sorted(names):
        try:
            src = local(root,name)
        except FileNotFoundError:
            if name in p.get("evidence", []) or name == p["source"]["path"]:
                raise
            continue
        rel = src.relative_to(root)
        require(rel.as_posix() == name, "use canonical relative input paths with /")
        target = dest/"snapshot"/rel
        target.parent.mkdir(exist_ok=True, parents=True)
        if src.suffix.lower() in DB_EXT:
            wal = Path(str(src)+"-wal")
            require(not wal.exists() or wal.stat().st_size == 0, "active WAL, request a consistent database export")
        shutil.copyfile(src, target)
        files[name] = digest(target)
        require(files[name] == digest(src), f"input changed while copying: {name}")
    return files


def pipeline(root, plan, dest, replay=False):
    start = time.monotonic()
    steps, issues, log = [], [], {}
    def checkpoint(name, **facts):
        steps.append(dict(stage=name, seconds=round(time.monotonic()-start, 6), **facts))
        dump(dest/"run.json",log)
    def attempt(name, func, fallback=None):
        try:
            return func()
        except Exception as e:
            issue = problem(name, e)
            issues.append(issue)
            return dict(status="failed", error=issue) if fallback is None else fallback

    dest.mkdir(parents=True, exist_ok=True)
    case = read_json(root/"case.json") if (root/"case.json").is_file() else {}
    case_id = case.get("case_id", plan["source"]["path"])
    log.update(case_id=case_id, version=VERSION, python=platform.python_version(), sqlite=sqlite3.sqlite_version,
               steps=steps, issues=issues, status="partial")
    dump(dest/"recipe.json",plan)
    (dest/"code").mkdir()
    for name in CODE:
        shutil.copyfile(Path(__file__).with_name(name),dest/"code"/name)
    log["inputs"] = snapshot(root,dest,plan)
    src = dest/"snapshot"
    checkpoint("snapshot",files=len(log["inputs"]))
    raw, meta = read_source(src, plan["source"])
    dump(dest/"raw.json",raw)
    dump(dest/"source.json",meta)
    checkpoint("import",records=len(raw),columns=len(meta["columns"]))
    rows, quality, events = prep(plan,raw,meta)
    dump(dest/"plan.json",plan)
    dump(dest/"quality.json",quality)
    dump(dest/"events.json",events)
    dump(dest/"clean.json",rows)
    table(dest/"clean.csv",["_record",*plan["fields"]],rows)
    checkpoint("clean",retained=len(rows),excluded=quality["excluded"],events=len(events))
    require(rows, "no rows survived mandatory filters; inspect quality.json")
    stats, pairs, members = describe(plan,rows,quality)
    dump(dest/"members.json",members)
    dump(dest/"stats.json",stats)
    dump(dest/"pairs.json",pairs)
    table(dest/"stats.csv",list(stats[0]),[dict(s, group=json.dumps(s["group"],ensure_ascii=False)) for s in stats])
    for s in stats:
        if not s["n"]:
            issues.append(dict(stage=s["id"], category="undetermined", detail="no valid numeric observations"))
    if plan["by"] and not quality["group_eligible"]:
        issues.append(dict(stage="group",category="undetermined",detail="no group assignments"))
    checkpoint("describe",statistics=len(stats),correlations=len(pairs))
    comparisons = []
    for i, item in enumerate(plan.get("compare",[])):
        rec = attempt(f"compare[{i}]",lambda: compare(src,item,raw,plan))
        if rec["status"] == "mismatch":
            issues.append(dict(stage=f"compare[{i}]",category="source_mismatch",
                               detail="resolve raw differences, see comparisons.json"))
        comparisons.append(rec)
    dump(dest/"comparisons.json",comparisons)
    queries = []
    with closing(sqlite3.connect(":memory:")) as db:
        checks = sql_check(db,rows,plan,stats)
        dump(dest/"crosscheck.json",checks)
        for i, item in enumerate(plan.get("queries",[])):
            rec = attempt(f"query[{i}]",lambda: query(src,item,db))
            if rec["status"] == "empty" and not item.get("allow_empty"):
                issues.append(dict(stage=f"query[{i}]",category="empty_result",detail="check filters and units"))
            if any(rec.get("nulls",{}).values()) and (item.get("allow_null") is False or
                   ("/" in item.get("sql","") and not item.get("allow_null"))):
                issues.append(dict(stage=f"query[{i}]",category="null_result",
                                   detail="NULL in projection; inspect denominators and missing inputs",
                                   nulls=rec["nulls"]))
            queries.append(dict(spec=item,**rec))
    dump(dest/"queries.json",queries)
    checkpoint("reconcile",sql_checks=len(checks),comparisons=len(comparisons),queries=len(queries))
    with warnings.catch_warnings(record=True) as warns:
        warnings.simplefilter("always")
        tests = []
        jobs = plan.get("tests", [])
        for index, job in enumerate(jobs):
            partial = dict(plan, tests=[job])
            tests.extend(attempt(f"inference[{index}]",lambda: inference(partial,stats,members,rows),[]))
        # Keep the planned family size when a separate test fails.
        holm(tests, len(jobs))
        log["warnings"] = [str(w.message) for w in warns]
    for mod in ("scipy","numpy","openpyxl"):
        if mod in sys.modules:
            log[mod] = sys.modules[mod].__version__
    log["planned_tests"] = len(jobs)
    dump(dest/"tests.json",tests)
    checkpoint("inference",completed=len(tests))
    fig = attempt("figure",lambda: render(plan,stats,rows,members,dest),{})
    if fig and not replay:
        try:
            log["png"] = preview(dest)
        except Exception as e:
            log["preview_error"] = str(e)
    checkpoint("visualize",figure=fig)
    limits = ["筛查阈值仅作复核线索。抽样机制、重复观测与组间混杂可能影响外推。"]
    if not tests:
        limits.append("统计描述限于当前样本。未完成独立性与模型假设验证，不推断总体差异。")
    if quality["counts"].get("key_conflict") or quality["counts"].get("missing_key"):
        limits.append("存在主键冲突或空键，请对照 events.json 逐条核实观测单位。")
    if quality["counts"].get("bad_type") or quality["counts"].get("outside_domain"):
        limits.append("类型或范围异常已按规则置空，可能改变各指标的有效分母。")
    if quality["missing_group"]:
        limits.append("存在缺组记录，分组样本之和可能小于总体。")
    if any(r["status"] != "ok" for r in pairs):
        limits.append("部分相关系数因常数或样本不足无法定义，见 pairs.json。")
    limits += log["warnings"]
    a = dict(case_id=case_id, status="partial" if issues else "computed", source=meta,
             quality=quality, stats=stats,pairs=pairs,tests=tests,figure=fig,
             comparisons=[{k:r[k] for k in ("status","matched","base_n","reference_n") if k in r}
                          for r in comparisons],
             queries=[dict(name=q["spec"].get("name",f"Q{i+1}"),status=q["status"],n=q.get("n"))
                      for i,q in enumerate(queries)],sql_checks=len(checks),issues=issues,uncertainty=limits)
    dump(dest/"summary.json",a)
    (dest/"report.md").write_text(render_report(a,plan),encoding="utf-8")
    log["status"]=a["status"]
    checkpoint("report",status=a["status"])
    dump(dest/"manifest.json", {p.relative_to(dest).as_posix():digest(p) for p in sorted(dest.rglob("*"))
                               if p.is_file() and "__pycache__" not in p.parts})
    return a


def run(root,out,planfile):
    out.mkdir(parents=True,exist_ok=True)
    require(not out.is_relative_to(root) and not root.is_relative_to(out), "separate input and output roots")
    dest = out/"audit"
    if dest.exists():
        require((dest/"recipe.json").is_file(), "use an empty output or a managed audit directory")
    case = read_json(root/"case.json") if (root/"case.json").is_file() else {}
    partial = dict(case_id=case.get("case_id"),status="partial",sources=["audit/run.json"],
                   uncertainty=["analysis in progress; output_contract not yet filled"],changes=[])
    result_file=out/"result.json"
    def save_partial():
        if not result_file.exists() or read_json(result_file).get("_flow_draft") is True:
            dump(result_file,dict(partial,_flow_draft=True))
    save_partial()
    tmp = Path(tempfile.mkdtemp(prefix=".compute-",dir=out))
    try:
        a = pipeline(root,read_json(planfile),tmp)
    except Exception as e:
        issue = problem("pipeline",e)
        dump(tmp/"failure.json",issue)
        if (tmp/"run.json").is_file():
            failed = read_json(tmp/"run.json")
            failed["status"]="failed"
            failed["issues"].append(issue)
            dump(tmp/"run.json",failed)
        partial["uncertainty"]=[issue]
        save_partial()
        print(json.dumps(dict(status="failed",details=issue,checkpoint=tmp.name),ensure_ascii=False))
        return 2
    if dest.exists():
        backup = Path(tempfile.mkdtemp(prefix=".previous-",dir=out))
        dest.rename(backup/"audit")
    tmp.rename(dest)
    partial.update(analysis="audit/summary.json",changes=["audit/events.json"],issues=a["issues"],
                   uncertainty=a["uncertainty"] + ["fill original contract from the computed evidence"])
    save_partial()
    print(json.dumps(dict(case_id=a["case_id"],status=a["status"],n=a["quality"]["retained"],
                          stats=len(a["stats"]), issues=a["issues"], review="audit/report.md",
                          next="map actual contract to result.json, then check"),ensure_ascii=False))
    return 0 if a["status"]=="computed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["inspect","run","check"])
    parser.add_argument("plan",nargs="?")
    parser.add_argument("--root",type=Path,default=Path("/input"))
    parser.add_argument("--out",type=Path,default=Path("/app/output"))
    parser.add_argument("--replay",action="store_true")
    args=parser.parse_args()
    root,out=args.root.resolve(),args.out.resolve()
    try:
        if args.action=="inspect":
            require(root.is_dir(),"input root missing")
            print(json.dumps(inspect(root),ensure_ascii=False,indent=2,default=str))
        elif args.action=="run":
            require(args.plan,"expected path to JSON plan")
            return run(root,out,args.plan)
        else:
            from deliver import check
            errors,notes=check(root,out,args.replay)
            print(json.dumps(dict(passed=not errors,errors=errors,review=notes),ensure_ascii=False,indent=2))
            return int(bool(errors))
    except Exception as e:
        print(json.dumps(problem(args.action,e),ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.dont_write_bytecode=True
    raise SystemExit(main())
