"""One source of truth for narrative, tables and figure links."""
from html import escape
import json
from figures import fmt


def md(v):
    if v is None:
        return "—"
    if isinstance(v, float):
        return fmt(v)
    return escape(str(v)).replace("|", r"\|").replace("\n", " ")


def group(d):
    return ", ".join(f"{k}={v}" for k,v in d.items()) or "总体"


def render_report(a, p):
    q = a["quality"]
    counts = q["counts"]
    lines = [f"# {md(a['case_id'])} · 数据分析记录", "",
             f"数据源为 {md(a['source']['spec']['path'])}。{md(p.get('rationale',''))}", "",
             f"原始 {q['input']} 条，排除 {q['excluded']} 条，保留 {q['retained']} 条。"
             f"其中 {len(q['missing_group'])} 条缺少分组信息，可用于总体统计，分组统计覆盖 {q['group_eligible']} 条。",
             f"全行原始重复 {counts.get('exact_repeat',0)} 条，完整测量重复 {counts.get('measurement_repeat',0)} 条"
             f"（均计首条以外的记录）。按 {md(p['dedup'])} 处理，必填列为 {md(p['required'])}。",
             f"缺失 {counts.get('missing',0)} 格，类型错误 {counts.get('bad_type',0)} 格，"
             f"超出字典范围 {counts.get('outside_domain',0)} 格。分母见各指标的有效 n，空值不计入。",
             f"异常筛查范围为 {md(p['outliers'])}。启用时对 n≥4 的指标使用 1.5×IQR 围栏，"
             f"共标记 {counts.get('outside_fence',0)} 个值，主分析保留。去标记后的均值仅用于敏感性核对。", "",
             "## 可复算的描述统计", "",
             "样本标准差用 n−1 分母，四分位数在排序位置 (n−1)p 线性插值。表中展示至多 6 位有效数字，"
             "完整精度见 summary.json，— 表示未定义或不适用。", "",
             "|ID|组别|指标|单位|n|空值|均值|SD|最小值|Q1|中位数|Q3|最大值|标记|去标记均值|",
             "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for s in a["stats"]:
        cells = [s["id"], group(s["group"])] + [s[k] for k in
                 "metric unit n null mean sd min q1 median q3 max flagged mean_without_flags".split()]
        lines.append("|" + "|".join(map(md, cells)) + "|")
    lines.append("")
    for c in p["metrics"]:
        ss = [s for s in a["stats"] if s["metric"] == c and s["group"] and s["n"]]
        if len(ss) >= 2:
            hi = max(ss, key=lambda s: s["mean"])
            lo = min(ss, key=lambda s: s["mean"])
            if hi["mean"] != lo["mean"]:
                lines.append(f"- {md(c)} 的组均值极差为 {fmt(hi['mean']-lo['mean'])} {md(hi['unit'] or '')}"
                             f"（{hi['id']} 减 {lo['id']}），仅描述本样本的观测差。")
    if a.get("pairs"):
        lines.extend(["", "## 相关性", ""])
        for pair in a["pairs"]:
            r = pair
            lines.append(f"- {r['id']} {md(group(r['group']))}，{md(r['x'])} 与 {md(r['y'])} "
                         f"成对有效 n={r['n']}，Pearson r={fmt(r['pearson'])}，"
                         f"Spearman ρ={fmt(r['spearman'])}，状态 {r['status']}。相关性不能证明因果。")
    if a.get("tests"):
        lines.extend(["", "## 组间推断", "", md(p["independence"]), "",
                      "双侧 t 区间为未校正的 95% 区间。主检验共用一个 Holm 家族，每个指标的事后比较单独校正。"
                      "检验假设、组内分布与方差诊断见下表记录，诊断值无法证明独立性。", ""])
        for t in a["tests"]:
            lines.extend([f"### {md(t['metric'])} · {md(t['method'])}", "",
                          "~~~json",json.dumps(t, ensure_ascii=False, indent=2),"~~~",""])
    if a.get("figure"):
        f = a["figure"]
        lines += ["", "## 图与计算口径", "", f"![{md(f['y'])}](figure.svg)", "",
                  f"{f['legend']}。共 {f['points']} 个观测点，点与原记录的对应关系见 plot.json。"]
    lines += ["", "## 数据库与质量控制", "",
              f"清洗表在内存 SQLite 独立聚合，共核对 {a['sql_checks']} 组统计。"
              "原库查询单独记录，完整 SQL、参数与返回行见 queries.json。"]
    for i, r in enumerate(a["comparisons"]):
        lines.append(f"- 比较 {i+1} 的状态为 {r['status']}，匹配 {r.get('matched','—')} 条。详见 comparisons.json。")
    for i, r in enumerate(a["queries"]):
        lines.append(f"- 查询 {md(r['name'])} 的状态为 {r['status']}，返回 {r.get('n','—')} 行（queries.json 第 {i+1} 项）。")
    lines += ["", "## 限制与复核", ""]
    lines += ["- " + md(s) for s in a["uncertainty"]]
    lines += ["- " + md(e) for e in a["issues"]]
    lines += ["", "按统计 ID 在 members.json 找原记录序号，从 1 起按读取顺序查 raw.json。"
              "排除与修改见 quality.json 和 events.json。字段语义和步骤参数见 plan.json，来源与版本见 run.json。"]
    return "\n".join(lines) + "\n"
