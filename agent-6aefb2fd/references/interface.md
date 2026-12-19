# 调用接口和最小示例

脚本随 Skill 放在 `scripts/`，从安装目录直接运行，无需修改包或联网。以下使用 Python 3.10+，基准为 3.12。若只有 `python3` 则替换命令名。CSV、TSV、JSON、SQLite、描述统计、相关、SVG 和基本校验只用标准库。读 xlsx 可选 openpyxl 3.1+，`tests` 用 SciPy 1.11+ 及其 NumPy 依赖，完整 JSON Schema 检查可选 jsonschema 4+。有 rsvg-convert、Inkscape 或可加载的 CairoSVG 时自动尝试 PNG。需要时在有授权的环境安装相应项，例如 `python -m pip install "scipy>=1.11"`。先检查现有工具，缺库时保留可完成的部分。核心工具来源为本包源码。

## 可运行示例（合成称量记录）

在 Skill 根目录运行 `python scripts/example.py demo-run`，选一个尚不存在的路径。它建立输入、字典、模拟 SQLite、计划，实际执行并核验。简化输入的完整内容如下。sample 是文本编号，batch 是组，load_g 是克数，ND 缺测。规则仅排除完全相同的重复导入。

```csv
sample,batch,load_g
01,A,2
02,A,4
03,A,6
04,A,8
05,A,80
06,B,3
07,B,5
08,B,7
09,B,9
09,B,9
10,B,ND
```

下面的计划可直接保存为 `plan.json` 用于上述输入，换案例时请重新绑定。示例脚本还会查询清洗表。

```json
{
  "source":{"path":"weigh.csv"},
  "fields":{
    "sample":{"type":"id"},
    "batch":{"type":"category"},
    "load_g":{"type":"number","unit":"g","missing":["ND"],"min":0}
  },
  "metrics":["load_g"], "by":["batch"], "key":["sample"],
  "required":["sample","batch"], "dedup":"exact", "outliers":"group",
  "rationale":"按组汇总称量记录。仅移除相同的重复导入。",
  "compare":[{"source":{"path":"balance.db","table":"balance"},
              "columns":{"sample":"code","batch":"lot","load_g":"grams"}}],
  "queries":[{"path":"balance.db","name":"原始组数",
              "sql":"SELECT lot, count(*) AS n FROM balance GROUP BY lot ORDER BY lot"}]
}
```

示意输出（仅示例）为读入 11 行、保留 10 行、有效称量 9 个。A 组 5 个，均值 20 g，标记值 80 g 仍参与计算。B 组 4 个，均值 6 g。`python scripts/example.py` 无参数会在临时目录复跑示例并执行故障对照。

## 接口

```sh
S=/skills/weekly-skill/scripts
python "$S/flow.py" inspect --root /input
python "$S/flow.py" run /app/work/plan.json --root /input --out /app/output
python "$S/flow.py" check --root /input --out /app/output --replay
```

默认根目录即上例，输入与输出分开。路径用输入根下的正斜线相对路径。输出目录应为本次运行专用。每个案例独立计划。以下选项未列出的默认不启用。

|选项|约定|
|---|---|
|source|必含 path。CSV 默认首行为表头，encoding 默认 utf-8-sig，delimiter 为单字符。tsv 默认制表符。无表头才传 headers 数组。format 可指定 csv/tsv/data/json/jsonl/xlsx/sqlite 等。JSON 数组可用 pointer 如 /records，含对象的数组要求字段一致。xlsx 传 sheet 指定工作表。SQLite 传 table 或单条 sql 和 params，需稳定排序时用 ORDER BY。|
|fields|规范名映射到规则。from 指定原列，缺省同名。type 为 number、integer、category、text、id。unit 是转换后单位，note 写出处、原单位与理由。未声明列保留为文本。使用唯一列名，保留 _record 给脚本。|
|转换顺序|先去首尾空格，空串及 null 记缺失。顶层 missing 与列级 missing 均为代码列表，数值字段在换算前按十进制数值匹配等价写法，ID、类别和文本逐字比较。map 用字符串键显式换码。数值按 scale 乘、offset 加，最后判断整数、闭区间 min/max 和 allowed 列表。失败保留原值与原因，清洗值置 null。不要对未确认单位强转。|
|required、key、dedup|前两项为列名数组。必填缺失排除。key 仅检查完整键，空键另记。默认 keep。exact 只保留完全相同原始记录中的第一条。key-first 按输入顺序取完整键的首条，即使该条随后因必填缺失被排除。仅在明确要求时用。多个排除原因按行取并集。|
|metrics、by|均为列名数组，默认全部数值列、无分组。按多列组合分组，另有总体结果。各指标单独排空，缺组只进总体。outliers 取 group（默认）、global 或 off。落在闭区间 [Q1−1.5 IQR, Q3+1.5 IQR] 外的值标记并保留，n<4 不筛，IQR=0 提示复核。|
|pairs、figure|pairs 如 `[["x","y"]]` 输出成对完整的 Pearson 与平均秩 Spearman。figure 为 `{"y":"load_g","title":"Load by batch"}`，默认用首指标画带原始点的分布图，箱线两端为最小和最大值。加 x 数值列改为散点图。指标名及 unit 显示在轴上。|
|tests|例如 `[{"metric":"load_g","method":"welch","pairwise":true}]`。还须写顶层 independence 说明独立性依据，有两组时去掉 pairwise。其他 method 为 anova、kruskal。详见 decisions.md。|
|compare|数组。columns 从规范名映射到参考原列名。比较**转换前**相同单位的原始投影及出现次数，数值用十进制值，空字符串和 NULL 视作同类，其余文本精确比对。可用 digits 指定小数位就近偶数舍入，记录依据。加入键才能发现值跨键互换。raw_columns 记录原列名，record_pairs 按主表和参考表顺序列出匹配行号。相同重复行内部配对仅作计数。|
|queries|数组。path 指定实际 SQLite，或 @clean 表示内存清洗表 clean。仅只读 SELECT 或 WITH，params 传绑定值数组，列名需唯一。不要把 @clean 当成验证原数据库的证据。结果记每列 NULL 数。除法显式使用浮点分子和 NULLIF(分母,0)，另查零分母数。涉及斜线的 SQL 返回 NULL 时默认提示复核。确定允许 NULL 时设 allow_null 为 true，要求完整时设 false。查询违规记录且预期无违规时可设 allow_empty 为 true。|
|rationale、evidence|分析口径与理由文本，另列实际用到的字典等输入文件路径数组。仅加入任务许可交付的材料。|

## 结果回填

`audit/` 内 `raw.json` 以读取顺序从 1 编号，`snapshot/` 保留输入原件。`clean.json` 保留类型和 _record，CSV 供查看。`plan.json` 为展开规则，`events.json` 记单元格与重复事件，`quality.json` 记前后统计、剔除和围栏。`stats.json`、`pairs.json` 以 ID 连到 `members.json`。`tests.json` 使用统计 ID。`plot.json`、`figure.svg` 和 `report.md` 同源。`queries.json`、`comparisons.json`、`crosscheck.json` 可独立核查。汇总在 `summary.json`，环境、阶段、问题与哈希见 `run.json` 和 `manifest.json`。

以下展示模拟契约的 `finish.py`。在 `/app/work` 运行 `PYTHONPATH="$S" python finish.py`。必须按实际契约改字段及类型，完整示例在 `scripts/example.py`。绑定用 JSON Pointer，数字索引从 0 起。可为查询结果、额外计算和嵌套项增加绑定。

```python
from pathlib import Path
from sources import read_json
from deliver import publish
out = Path("/app/output")
a = read_json(out/"audit/summary.json")
result = dict(case_id=a["case_id"], retained=a["quality"]["retained"],
              statistics=a["stats"], evidence=["audit/report.md","audit/members.json"],
              changes="audit/events.json", limits=a["uncertainty"],
              chart="audit/figure.svg", status="partial")
links = {"/retained":"audit/summary.json#/quality/retained", "/statistics":"audit/stats.json"}
# 按实际任务验证完整性后再赋予相应状态，写明尚未解决的事项。
publish(out, result, links)
```

run 返回 0 表示内置计算完成，1 表示有局部问题，2 表示中止。查询错误、空结果、缺材料、证据不足与执行错误分开记录。中止时检查终端指示的检查点。将旧产物和失败检查点移至工作区的独立目录，保留必要的失败说明后在空目录复跑。可用 `python audit/code/flow.py run audit/recipe.json --root audit/snapshot --out 新目录` 重算分析层，再按交付的脚本生成结果。跨环境先核版本和浮点误差。

check 核验 case_id、可识别契约键、类型、人工绑定、输入与文件哈希。--replay 在临时目录重算并比较中间表、统计、图和报告，不比较时间戳与可选 PNG。自然语言、非标准契约、外部代码及未绑定字段需逐条复核。命令失败时按原任务处理并保留真实状态，不要为通过检查删改原契约。
