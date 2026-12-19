# 学术汇报制作与复核

## 适用条件

目标是用真实科研材料编排或修改一次限时汇报。输入可以是原论文、附录、数据文件、目标模板、起始演示稿与编辑要求。最终文件是可编辑 PPTX、讲稿、逐页证据、导出预览和结构化记录。复杂数学排版、定量读图、文献真伪和因果识别仍需领域判断。不能仅凭领域标签补写事实。案例另有交付规范时按其执行。

本目录为可独立部署的文本 Skill，沿用作者前期的 OOXML 模板工具。运行时不调用外部模型，不抓取外链，不依赖作者目录。指定文件均相对**运行命令时的工作目录**解析，建议用绝对路径。输入、工作、输出分目录，保留每个旧版本。对不可信附件使用隔离环境，禁用宏。

| 环节 | 来源、版本和使用条件 |
|---|---|
| 基本执行 | Python 3.9+ 标准库。scripts 中的代码随包提供，按 Office Open XML Transitional 结构读写 PPTX、POTX 和普通 XLSX |
| 真实渲染 | Linux 上优先用已有的 LibreOffice Impress 7+，PATH 内有 libreoffice 或 soffice。其他 Office 可另行导出 PDF 再复核 |
| PDF 与字体 | PyMuPDF 1.23+ 或 Poppler 的 pdftotext、pdfinfo、pdftoppm。缺少前两种阅读方案时可用 pdfplumber 0.11.9 和其 PDFium 依赖。pdffonts 和 fontconfig 用于字体核查。扫描页可配 Tesseract 与对应语言包。字体和原图应有使用许可 |
| 可选 | jsonschema 4.x 复核常规 JSON Schema。仅回归样例使用 python-pptx 1.0.2 和 openpyxl 3.1+ 构建独立测试输入。无需在正式案例运行示例 |

自建 Linux 环境可用发行版的 `libreoffice-impress poppler-utils fontconfig fonts-noto-cjk`，在自己的虚拟环境中按需执行 `python3 -m pip install pymupdf jsonschema python-pptx==1.0.2 openpyxl`。比赛中使用预装工具，先用 intake.py 探测。无图形界面时 LibreOffice 以独立用户配置运行，每次导出超时 150 秒。

## 最小调用示例

虚构的计时示例仅示意接口。输入为 [source.txt](example/source.txt)、[plan.json](example/plan.json) 和运行时生成的标准空白模板。示例模板使用版式 1、4，标题 idx 0、副标题或左栏 1、右栏 2、页码 12。处理其他文件时先查真实编号。

```sh
S=/skills/weekly-skill
mkdir -p /app/work/demo
cd /app/work/demo
cp "$S/example/plan.json" "$S/example/source.txt" .
python3 -c "from pptx import Presentation; Presentation().save('template.pptx')"
python3 -B "$S/scripts/deck.py" inspect template.pptx inventory.json
python3 -B "$S/scripts/run.py" plan.json out/talk.pptx
```

示意输出为两页 `out/talk.pptx`，第二页含可编辑表格和讲稿。表中两次计时为 30 s、24 s，差值 6 s，来源为示例 Table 1。一次配对无法估计波动。`talk.index.json` 关联各页与实测、来源、版本。导出成功时还有 `talk.pdf` 和 `talk-preview/page-001.png` 等真实预览。只做结构验证时在 run.py 末尾加 `--build-only`。单独导出后用原命令换成 `--pdf out/talk.pdf`，可追加 `--pdf-engine "WPS 14.0"` 等实测引擎与版本。`--build-only` 后的未导出提示是正常的阶段状态。

## 阅读材料与成稿计划

`python3 -B scripts/intake.py /input/case.json /app/work/scan` 要求索引目录为新目录。目录对应关系在 `scan/index.json`。核查 task.md、全部输入文件和各自的证据范围。必要时按物理页读提取的文本，回看刊印页码、附录图号和原图。`deck.json` 列出母版、主题字体和色板、layouts、槽的 idx 和百分比框、各页对象 id、表格、图表、图片摘要、隐藏页及备注。大文件可单独用 `deck.py inspect` 或 `review.py extract paper.pdf pages`。物理页和工作表从 1 起。不要把索引或识别结果当作唯一依据。

从任务约束反推页预算。先列会影响结论的证据、必要限定和冲突，再分配各页。摘要只用来导航。核对正文、方法、结果表、图注及补充文件是否同一批次、相同定义。把冲突的原文位置、取舍和未决问题留在页证据里。标题说明本页能支持的结论或问题，讲稿补充看哪一处、为什么和下一步。按每分钟约 260 个中文字或 135 个英文词作粗略试讲估时，超出分配 20% 时提示。这个估计不包含现场提问及全部停顿。若时间不足，保留关键对照、误差含义和限制，将次要推导移至备注。

`plan.json` 输入约定如下，相关字段可按实际任务扩充。

| 层次 | 写法 |
|---|---|
| 全稿 | case_id、audience、expected_count（含封面总数）、seconds（上限）、pages。整册生成填 template。用 start 指定适配底稿，可加 template_sha256、start_sha256 锁定版本。styles 按 role 设置通用样式 |
| 每页 | role、claim、seconds、notes、uncertainty、evidence。可加 claim_type、causal_basis、expect 和 review。若无可量化误差，说明未报告的范围及其后果。不要补造区间 |
| 版式 | layout 是布局文件尾号或清单键。items 的 idx 来自该版式，一槽只用一次。自设 box 为 [左,上,宽,高] 的页面百分比，需记 reason。只有 idx 的文字继承几何，额外给 box 会覆盖框。旋转、组合、母版继承和样例页私有元素需在原稿核查 |
| 文字 | 一个 item 有 role 和 text。可选 pt、bold、color（主题色名或 #RRGGBB）、latin、ea、align（l/ctr/r）、anchor（t/ctr/b）、bullet。属性覆盖同名样式。role 为 folio 时写原生页码，无需 text。先查母版是否已编号 |
| 旧页去向 | 有 start 的换版填每页 from_pages 及 change。例如 `"from_pages":[2,3],"change":"合并同条件的两组对照"`，新增页用空数组。删除旧页在顶层填 `"removed":{"4":"与原第 3 页重复"}`。可拆分、重排或合并，交代遗漏和保留项 |
| 证据 | source 原始路径，locator 为章节、图表与面板、实验编号或单元格。PDF/PPTX/XLSX 必填 page。保留短引文 quote、来源名称、计算 calculation、单位、条件、裁图区域、精度和不确定性。页内可用 claim_id 指向多条主张 |

## 图表与证据

数值可直接写在页面，但反复出现或参与计算时建议给出绑定。以下仅为数据接口示意，需替换为本例的真实输入。

```json
{
  "bindings": {
    "a": {"source":"time.csv","locator":"A 行 B2","cell":[2,2],"group":"A","header":"Time (s)","unit":"s","metric":"time","condition":"same device"},
    "b": {"source":"time.csv","locator":"B 行 B3","cell":[3,2],"group":"B","header":"Time (s)","unit":"s","metric":"time","condition":"same device"},
    "gap": {"op":"-","args":["a","b"],"unit":"s"}
  }
}
```

若 A 大于 B，页内写 `"comparison":{"left":"a","relation":">","right":"b","difference":"gap"}`。关系可选 `<`、`>`、`=`。difference 可省略，若给出须为两值精确的非负差。另行判断指标方向是越大越好还是越小越好。用 `python3 -B scripts/evidence.py plan.json ready.json` 预检，再将**未展开的原计划**传给 run.py。

- 数据表行列从 1 起且计入表头。CSV 默认逗号分隔，TSV 自动使用制表符。默认第一列为组别、第一行为列名，group_col 和 header_row 可调整。XLSX 按工作表物理行列取缓存原值，保留空位，缺公式缓存不自行求值。核查日期、百分数显示、合并、隐藏行和有效位。表头、原组名可用 header、group 锁定，展示时译名另给 display_header、display_group。
- 文字来源用 quote 加 value 字符串。组名必须在短引文中唯一，紧接着的第一个数字应为目标值，unit 紧随其后。若文字复杂，选更精确的原文或保留图证和人工核对。不能把同页出现同一数字当作论据成立。请复核组别、分母、时间基准、置信区间、显著性和符号。确认术语、正负号、上下标及文献编号在封面、正文与讲稿一致。
- 按依赖顺序定义纯数值，再用 +、-、*、/ 或 pct_change（第一项变为第二项的相对百分比）。places 指定十进制四舍五入位数。核查同量纲和零分母。两个以百分数表示的值相减以 pp 表示百分点，避免和相对变化混用。不要将含 % 的文字直接作为算术输入，换算时保留依据。直接单位和比较词检查是有限规则，否定、复合条件、词义和推断强度需单独复核。
- 图号、单位、面板和误差定义写进可编辑图注及证据。页内数字检查会提示尚未关联的数值，包括图表分类、讲稿和限制。图号、脚注年份、公式及范围可能产生误报，逐项解释。图片像素内的数值必须另看原图。

下面的对象分别作为不同页面的 item 使用，正式数据来自原材料。

```json
[
  {"role":"data","idx":1,"table":[["Group","Time (s)"],["A","{{a}}"],["B","{{b}}"]],"widths":[1,1.4],"pt":18},
  {"role":"plot","idx":1,"chart":"column","names":["Time (s)"],"axis":"Time (s)","series":[[["A","{{a}}"],["B","{{b}}"]]],"labels":true},
  {"role":"plot","idx":1,"native":{"file":"start.pptx","page":2,"frame":1},"series":[[["A","{{a}}"],["B","{{b}}"]]]},
  {"role":"figure","idx":1,"image":"panel.png","alt":"原图号、面板和读图要点"},
  {"role":"caption","box":[6,80,85,7],"pt":14,"text":"原图号、条件与计量单位"}
]
```

**原生重绘**支持 column、bar、line 的完整同序分类数据。给出一组或多组 series，每组都是 [分类,数值] 序列。names 与系列一一对应，axis 写明指标单位，category 可给分类轴名。format 可用 General、0.0 或 0.00 等，不作隐式百分数转换。有数值标签时默认不画网格线，避免线条穿过文字。可用 `gridlines` 单独设置。不要把不等间隔的数轴当作分类折线，不擅自省略原图的误差棒或零值。内嵌工作表的来源行在绘图区域外。核查可编辑表、图、缓存和工作簿。工作簿里不保留重绘前的数据处理公式，应另存源表与计算方式。

**迁移**使用原页顶层 graphicFrame 的一基编号 frame，支持原生表和标准内嵌图。声明与原图一致的实际 series，用于逐项回读。保留工作簿并比对摘要和普通范围引用。外链、活动对象、复杂多级分类、缺失点、动态公式、SmartArt、组合内嵌对象及特殊主题需另查。保留原图的场合，用 `review.py crop paper.pdf 5 32 90 530 420 panel.png` 按 PDF 物理页与左上角点坐标 x0 y0 x1 y1 以 216 dpi 截图，检查四边提示。无 PyMuPDF 时可用 `pdftoppm -f 5 -l 5 -singlefile -r 216 -x 96 -y 270 -W 1494 -H 990 -png paper.pdf panel`。PNG/JPEG 等比放入。图像无法等同于原生图表，数据缺失时说明边界。

## 定点改稿

以原稿为底，保留页序和母版。输入原稿只读。下面是依次执行的语法示例，实际使用时检查对象后选取相应操作。

```json
{
  "start":"original.pptx",
  "edits":[
    {"page":2,"id":3,"cell":[2,1],"old":"Old","new":"Prior","reason":"统一表格术语"},
    {"page":2,"part":"notes","old":"first run","new":"prior run","reason":"统一讲稿术语"},
    {"page":3,"part":"notes","sync":true,"reason":"补齐该页完整讲稿及来源"}
  ]
}
```

- 页码从 1 起，id 来自清单中的现有对象。支持同一段跨 run 的唯一精确匹配，替换文字采用首 run 样式。表格重值时使用 id 和 cell。遇到多处命中不会猜选。无法一次替换多段或跨自动字段。sync 仅在整页备注需要更新时使用，它把指定页的备注正文替换为 pages 对应项的讲稿、证据与限制，或在缺失时新建。保留需要的原内容。notes_sources 为 false 时不自动追加定位，仍需按案例提供证据。
- 替换单张原图可用 `{"page":2,"id":5,"image":"replacement.png","old_sha256":"从清单读取的原图摘要","alt":"完整替代说明","reason":"换回论文原图"}`。只支持普通无裁切、显式位置的顶层位图。新增关系，避免改动共享原图。保留包内原媒体，不能用于删除敏感信息。
- `python3 -B scripts/edit.py changes.json revision/talk.pptx` 单独写出修订及 diff。完整流程请补上实际 case_id、页数、时间与 pages，涵盖所有成品页的主张、完整讲稿、证据、限制和改动，使用 run.py。小范围改稿可不列 items，若列出请按对象 id 对应改后的内容。改动图表数据、换模板或重新编页时根据要求走整册编排或用案例工具处理，不能悄悄改动未授权页面。

## 交付与复核

首次 `run.py plan.json out/talk.pptx` 使用新目录或新文件名。日志按阶段写入，0 表示已执行，仍需核查告警。`--strict` 遇证据疑点可在出稿前停止，待复核返回 3。渲染失败返回 2，保留可编辑稿及错误。`--build-only` 只构建，`--pdf out/talk.pdf` 回读同一版独立导出件，先验证计划、来源、成稿和已有报告摘要。更改内容就建新版本。版本名取顶层 `version` 或文件名，再加计划、输入与脚本摘要。顶层 `previous` 可指上轮 PPTX，`revision_reason` 记本轮修改原因。changes 文件按页序对照原生对象、图表数据与备注。换页、颜色和实际渲染差异还要目视复核。原始任务底稿用 `start`，两者独立。可从上版原计划、原材料和日志命令复跑。每个版本单独留存，交付目录只放最终版和题目要求的记录。

| 产物后缀 | 复核依据 |
|---|---|
| .plan.json、.evidence.json、.evidence.check.json | 原计划、展开的逐页内容、引文命中、数值来源、演讲顺序与秒数 |
| .layout.json 或 .diff.json | 每个槽和图表、原始媒体、布局偏差，或局部修改前后及未变部件数 |
| .verify.json、.changes.json | 关系与原生对象、图表数据、旧页去向、删除理由和反向索引 |
| .review.json、.run.json | 渲染器、画布、页数、字体与逐格 PDF 文本，命令、时间、异常、脚本及输入摘要 |
| .index.json | 从交付文件读回的逐页索引，含原主张、备注、证据、预期、实测、图表、版本、待复核页及文件摘要 |

`python3 -B scripts/finish.py /input/case.json /app/output/talk.pptx` 重新生成索引。最稳妥的办法是根据实际 output_contract 编写结果，按需提取索引片段。如果字段一一对应，可在工作区写 fields.json。以下为**虚构接口**，字段名和类型不能照搬。

```json
{
  "presentation":"@deck",
  "slides":"@pages",
  "pdf":"@pdf",
  "previews":"@previews",
  "changes":"talk.changes.json",
  "status":"partial",
  "limitations":["示例尚未复核字体替换"]
}
```

```sh
python3 -B "$S/finish.py" "$C" "$D" fields.json --replace-draft
python3 -B "$S/contract.py" "$C" "$O/result.json"
```

S、C、D、O 沿用 SKILL.md 中的实际路径。独立字符串 `@索引顶层键` 读取对应值，case_id 默认取原案例。上例所用路径为相对输出目录的文件名，要求绝对路径时自行按契约写。`--replace-draft` 先在工作目录备份旧结果，再以验证后的新内容替换。运行状态和复核意见由执行者据实填写。对于严格嵌套、特定值域、另附讲稿文件或限制文件数等要求，直接组装并复读实际交付件。contract.py 只识别常见字段列表、键值结构和部分 JSON Schema。描述式条款、允许的空值、严格文件名单及证据是否成立需要逐项判断。

逐页看真实导出。核对主张、讲稿、模板、页数、顺序、标题与图注、页脚、表格首末单元、裁图四边及字体。与原稿并看未编辑页。每个偏差记录受影响的页和对象、预期与容差、实测、修复及复查。局部重叠超过 1 pt、图片低于 120 ppi、图框差约 4 pt 会提示，均需判读。估算行高只用于显式字号。优先删重复信息、移细节入讲稿或换合适的槽位。不能靠缩到难以辨认来解决超页。`fc-match`、pdffonts、实际导出字体可交叉验证。图表按画框内的文字核查轴名、图例和分类。新建单系列图有可识别的标签时，按分类中心查找对应值。多系列、换行标签、没有标签或仅有图像时需要目视对照。图表像素高度、中文术语跨行、复杂表格和字体别名无法只靠程序判定。自动状态只表示程序检查覆盖的范围。缺图或缺原稿时列出缺失项，无法确定时说明证据矛盾或不足，执行失败时保留命令与错误。不得将缺失的导出件或估计增益写成实测。

## 可复跑的自测

从 Skill 根目录运行 `python3 -B example/compare.py`、`python3 -B example/stress.py` 以及 `python3 -B example/check.py`。前两项可加 `--engine 另一版本根目录 --report 结果.json`，使用同一批虚构材料、故障与对照。第三项检查原生对象及跨 run 编辑。

用最小示例的空白模板执行 `python3 -B example/rendercheck.py tests-preview --template template.pptx --render --audit`，在新目录构造 1 份正确稿和 5 份故意改错的稿。缺少 LibreOffice 时先去掉 `--render --audit`，用同一 Office 引擎把 original、axis、moved、category、no-plot、swapped 六份 PPTX 分别导出为同名 PDF，再运行 `python3 -B example/rendercheck.py tests-preview --audit`。检查用同一未改的原稿比对六份 PDF，结果见 `measurements.json`。所有故障件只用于隔离测试。

对照方法和边界见 [SUBMISSION.md](SUBMISSION.md)。这些检查不能替代正式 Agent 的平台对照。
