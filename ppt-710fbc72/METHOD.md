# 操作说明 · 3.0

适合有真实目标模板的科研组会、答辩、跨学科限时报告。输入和成稿可含二进制；Skill 安装目录只有文本。本项目保留首版模板工具，复用作者同系列的证据、原稿编辑和复查脚本，按 ECMA-376 Transitional 格式读写，路径相对当前工作目录解析。只使用已获授权的本地文件，不抓取外链，不运行宏。

## 关键接口

Skill 不依赖同仓库的其他目录。常规输入、生成和结构回读可用 Python 3.9+ 标准库，PDF 解析与导出依赖见下文。先从 `example/plan.json` 仿写。当前独立版在上一版源码上实现，部署不需要旧目录或外部 Skill。保留原始计划，运行命令一律传原计划，`*.evidence.json` 是展开快照。路径从启动命令的工作目录解析，输入使用绝对路径最稳妥。正式运行不执行样例。下列接口段落中的 S 指 `/skills/weekly-skill/scripts`。在部署示例中 S 重设为 Skill 根目录。

### 选版、复用与交付

- 设置页面 "layout":"auto"，或对指定 layout 设置 "fit":true。items 中可省略 idx，脚本按角色、槽类型、内容大小与空间约束匹配。顶层或每页可写 "layouts":[2,4] 限定候选，"reserve":[[84,2,11,6]] 表示预留矩形百分数。先保证不重叠、无越界和保留区冲突，再比较估算排字风险、角色匹配、图片留白和闲置槽。每版最多搜索 4000 个状态。自动分配只考虑横向常规布局，横排和竖排混合时人工确认。人工指定 box 的对象不占用槽，除非同时指定 idx。完全手动排版时 reserve 与小型装饰冲突会记录在 *.layout.json。读取 placement 的候选及风险，不能放置时检查冲突项，按实际模板给多出的图注等对象安排 box。先写源计划再用 `python3 -B "$S/scripts/layout.py" plan.json slots.json` 查看，使用新文件名，不用 slots.json 替代计划。
- 同模板样例页可写 "sample":{"page":1,"keep":[5,7],"background":true}，从样例页继承其真正的版式，按需保留指定的无文字、无占位静态图形和位图，以及该页独有的背景。每个 item 用 sample_id 复用目标样例对象的 idx 和原始几何。ID 查 template.json，不复制样例的正文、超链接或动画。图形在内容下层，先审查使用授权、原图是否包含旧数据。组合、旋转、特殊效果、嵌入式矢量和图形内文字应单独核实。保留区仅估计小型图片和文字标志，更复杂的装饰自行加 reserve。
- 可新建原生图。直接使用 {"role":"chart","chart":"column","axis":"Time (s)","names":["Time"],"series":[[["Old","{{prior}}"],["New","{{current}}"]]]} 并配合自动选版或指定位置。chart 支持 column、bar、line，只接受有序分类和每组完整观测；数值来自原材料，禁止把缺失值补零、连线跨越缺口或从位图估读。单位放到 axis，系列标签用 names，labels 控制数值标签，format 可为 0.00 等定点精度。时间间隔不等时勿用等距分类折线。原文指定误差条或散点关系时保留源图，或迁移原生对象并核实完整性。
- run.py 还保存输入计划、文件摘要与 *.index.json。若要比较上一轮成稿，顶层另填 previous 路径与 revision_reason，按页序比较变化。previous 与最初的 start 分开。阅读每页 flags、来源、继承和预览，在人工作出判断后按实际合同写映射。例如案例只要求 case_id、deck、pdf、pages、status 时，mapping.json 可以是 {"deck":"@deck","pdf":"@pdf","pages":"@pages","status":"partial"}，case_id 自动补入。用 `python3 -B "$S/scripts/finish.py" /input/case.json /app/output/deck.pptx mapping.json`。为保留旧 result.json，覆盖草稿需加 --replace-draft 并备份。映射只对整个字符串生效。若页对象有其他约束，按真实契约重组字段再写。脚本不能替代目视或判断事实。

- 原稿的每个顶层图片、表格和图表会进入 source_visuals。按实际媒体摘要和裁切参数、表格内容或迁移的原始图表框记录它们的去向。若某个旧对象被删除、重绘或并入文字，在计划顶层给出 "visual_changes":{"2/3":"原第 2 页对象 3 改画到新稿第 4 页，原纵轴单位与原文不符"}。这段文字只说明处置理由，不自动证明正确。组合内单独元素、重复装饰和同图多处复用需人工复查。
- 案例要求的字段名与内部索引不同时，可逐页选择。下例只是接口示意。@ 后写索引的字段名，@page. 后写页字段。需要原样保留 @ 前缀时用 @@。复杂映射可直接自行组装 JSON。动笔前先打开 *.index.json 看真实数据。自动结果不产生对科学结论或演讲质量的判定。若只完成部分，明确列出未完成项、影响、原因和恢复建议。

~~~json
{
  "deck": "@deck",
  "pdf": "@pdf",
  "pages": {"$pages": {
    "slide": "@page.page",
    "claim": "@page.claim",
    "sources": "@page.evidence",
    "notes": "@page.notes",
    "change": "@page.change",
    "uncertainty": "@page.uncertainty",
    "observations": "@page.observed"
  }},
  "status": "partial"
}
~~~

### 把数值绑定到组别和单位

```json
{
  "bindings": {
    "a": {"source":"time.csv","locator":"A 行 / Time (s)","cell":[2,2],"group":"A","header":"Time (s)","metric":"time","unit":"s","condition":"same device"},
    "b": {"source":"time.csv","locator":"B 行 / Time (s)","cell":[3,2],"group":"B","header":"Time (s)","metric":"time","unit":"s","condition":"same device"},
    "gap": {"op":"-","args":["a","b"],"unit":"s"}
  }
}
```

当 A 大于 B 时，在页内写 `"comparison":{"left":"a","relation":">","right":"b","difference":"gap"}`，允许 `>`、`<` 和 `=`。difference 可省略，若给出必须是两项相减的非负绝对差，按未舍入值验证。相对变化用 pct_change 单独展示。检查语义时还要确认指标是越大越好还是越小越好。每页多项比较可拆成多个派生绑定，comparison 只校验主比较。绑定差值后，脚本在主张和标题等短文本中尝试核对常见直接比较词和组名，例如“加盖杯高出”和“新组少用”。只支持部分紧邻数字的单位及同义词。比较词省略、否定、嵌套比较、自由改写、复杂单位和没用绑定的文本须人工核对。

- CSV/TSV 默认第一列为行组别，第一行为列名。`group_col`、`header_row` 可指定其他一基位置。group、header、unit 为可选断言，分别核查原组别、原列名和单位。unit 应确实出现在值或列名中。展示表格默认把第一列视为组别、第一行视为标题，使用 `[["Group","Time (s)"],["A","{{a}}"],["B","{{b}}"]]`。翻译或简写时明确声明 `display_group` 和 `display_header`。复杂多级表先人工厘清行列和合并关系。
- 文字来源使用短且完整的 quote 和 value。group 必须唯一，组名后第一个数就是目标值，unit 要紧随数值。若句中有其他数字夹在中间，缩小引文，或改用表格单元、图证和人工判定。不要把有歧义的句子简化成不存在的原引文。数值运算前核对 metric、condition 和 unit，填写后脚本检查一致性。研究本身比较不同条件时写明共同的控制条件，组间差异放到组名或另加说明。
- 展开前保存的绑定位置可核对标题、表格、论点、备注与限制。对确需语义判断的内容，保留 claim_type、证据范围、推断理由、反例。claim_type 为 causal 时给 causal_basis。outline 会列出每页标题、主张、时间和复核提示。按每分钟 260 个中文字符和 135 个英文词估算，超过分配时间 20% 时提示试讲，无语音合成也无实测语速承诺。

### 图表、对象和导出

给迁移图表的 item 增加 `"series":[[["A","{{a}}"],["B","{{b}}"]]]`，最外层按图表在页面 XML 中出现的顺序及系列顺序列出，每个系列由成对的分类与数值组成。常规分类图或散点图回读缓存和原稿中内嵌工作簿的字节摘要。多级分类、动态公式、缺失点、外链和无缓存图表需单独复核。相同的工作簿只能说明迁移时未改变，不能证明原始公式正确。仅有位图时不要伪造数值。标明图号、面板、分组、采样单位和误差区间类型。核对黑白打印下的图例区分度，新增数据图不用颜色作为唯一编码。

`verify.py deck.pptx` 独立检查内部关系、内容类型、重复 ID、备注回链和表格类型。可加 `--plan deck.evidence.json --out checks.json` 核查图表。未进行完整 XSD 验证。定点修订指定对象时，items 可以只列待查表格，使用 `id` 定位现有对象。PDF 审查按原生表格单元区域统计词中心，对比每格文本。字体替换、行高变化和阅读顺序均可能误报，合并表格需目视复核。保留真实导出和复查意见。

`run.py` 默认尽早保存成稿，使用 `--strict` 时证据预检、回读、映射或导出待复核会返回 3；渲染缺失时返回 2。严格模式下有预检疑点先读 `*.evidence.check.json` 再修订。`review` 需复核，`partial` 表示未完成，`automated_checks_passed` 仅表示自动检查通过。执行异常从 `*.run.json` 定位阶段。复跑使用全新目录。

### 复核位置和来源

- 每页 review 的 objects 记录实际对象 id、占位 idx、框位置是否继承、版式框百分比、实际点坐标、文字区域和字号。以 1 pt 容差检查几何，文字按 PDF 词中心与框边约 2 pt 余量定位。显式字号与可测 PDF 字号相差超过 1 pt 时提示。可给文字项设 min_pt。渲染后的字体别名、合字、旋转和混排可能需要人工排除误报。没有 spans 时只保留可测项。按模板用 role 为 footer、idx 指向 ftr 的原生槽，避免在模板页脚上又写一层。folio 用原生 sldNum 槽。
- 原图用 review.py crop 会同时生成 fig.png.crop.json。保留此文件，使用同一工作目录。给 image 项写原编号、面板和读图要点作为 alt。在该页 evidence 写入原 PDF 文件 source、物理页 page、图号 locator 及相同的 crop 数组。复核对照原 PDF、裁切图、嵌入媒体的摘要和坐标，截字会告警。使用外部裁图工具则保留独立日志，不能自动证明原图身份。页码和图表地址与研究数值分开核对，复杂的多面板、跨页或重新编号请明确列出对应关系。
- 原生图表还检查内嵌 XLSX 的普通连续横向或纵向区域，包括类别、系列名和缓存值。公式只核对缓存，须另行复算。动态范围、复合图和工作簿缺失需人工判断。对临床或实验性结果逐项核对单位、分母、比较基准、误差条类型、显著性条件及统计量精度，保留反例。
- 每页可补充 layout_reason、review_note、acceptance 和 change，明确为何选版、可接受偏差与未决项。保留每次输入计划，复读后把实际发现和修复证据放入结果契约允许的字段。脚本不会代填目视结论。

### 导出可读性与来源核查

- 有 PyMuPDF 时，按 PDF 字符区间在本页真实预览采样。单一 RGB 至少占采样点的 55% 才估计前景色与局部背景的亮度比。常规正文低于 4.5、大字低于 3 提醒复核，标题小于 18 pt、正文小于 14 pt、图注小于 11 pt、表格小于 10 pt 为宽松的异常提醒。可在 item 或 styles 中设 min_pt、min_contrast。页码和页脚默认只记录对比度。照片、渐变、透明叠加、表格边线和遮挡可使采样失真。表中 sampled 小于 total 时尤其需要补查。以上启发式阈值不是题目的强制评分线。
- 当文字在目标区域完整出现，度量字号相符，边界未超出容差，且该 role 在本页唯一，估算排字风险移入 fit_observations，保留原预警。PDF 跨框判据留出 2 pt 或 0.21 倍字号的字体度量误差，取较大值。Poppler 回退按词坐标分别核对各框，避免双栏按行串读；没有足够数据时不报告颜色或精确字号已验证。
- 讲稿仅对和 seconds 一致的开头时间标注如【45 秒】或 [45 s] 免作研究读数。图表编号需有本页证据，图文定位还用原始物理页文本核对显式的 Figure、Table、图、表及简单子图编号。扫描件、跨页图注、多面板和编号重排需逐图标注。页上找到相同编号仅支持定位，不能证明该图就是主张依据。
- 实际编辑必须从未展开的计划复跑。保留 bindings，避免派生数字失去计算过程。若在构建与外部 PDF 复核之间替换了脚本、原稿、输入计划或审查文件，重新构建一次新版本。软件缺失时记录可恢复路径，不把手工 PDF 冒充 Office 导出。

### 本地对照

`python3 -B example/compare.py --report checks.json` 在内存注入 12 个错误并运行两项正常对照，无需额外库。对早期版本用 `--engine 旧版Skill目录` 指向含 scripts 的根目录。两个版本在相同计划上逐例比较，旧版存在漏检时返回 1。若评估真实使用增益，固定相同模型、输入、模板、任务和预算，分别记录每次页级错误、返工页、用时与未交付项，再比较重复运行分布。脚本单元测试不代表 Agent 或正式评测增益。

在示例工作目录完成下节运行后，执行 `python3 -B "$S/example/probe.py" out/talk.pptx --out checks-objects.json`，对原版双栏示例的临时副本逐项注入成稿错误。脚本依赖未改动的示例结构、计划、模板、source.txt 与同名真实 PDF，检查前不传 layout 日志。比较旧版可追加 `--engine 旧版目录`，要求提供相同的 review.audit 接口。退出 1 表示存在漏报或误报。此测试及 compare.py 均只供本地自查。正式运行只用案例输入。

对照专用的 example/transfer.py 从同一虚构输入生成 8 份测试稿，故意包括白底白字和超框负例，不能交作实际成果。在下文示例工作目录用 Skill 根目录作为 S。构建只运行一次，分别由同一引擎导出，之后用两个版本的检测器读取同一批 PPTX、PDF 和展开的计划。另有 6 条仅检查证据计划的试验。返回 1 表示存在漏报或误报。

~~~sh
python3 -B "$S/example/transfer.py" build probes
soffice --headless --convert-to pdf:impress_pdf_Export --outdir probes probes/*.pptx
python3 -B "$S/example/transfer.py" compare probes --out check.json
# 仅在拥有兼容版检测器时追加 --engine 旧版Skill根目录
~~~

## 部署与复跑

Python 3.9+ 标准库即可检查模板和生成文件。PDF 预览用 LibreOffice Impress 7+ 的 soffice 或 libreoffice 命令及 PyMuPDF 1.23+，或 Poppler 的 pdftotext、pdftoppm、pdfinfo、pdffonts。Linux 可用发行版包 `apt install libreoffice-impress poppler-utils fontconfig fonts-noto-cjk`，可选虚拟环境 `python -m pip install pymupdf jsonschema`。扫描件另需 Tesseract 和相应语言包。优先使用环境已有工具。无需网络服务。字体须有使用授权；迁移前 `fc-match '字体全名'`，发现回退时记录原字体、实际字体与受影响页。可用 Noto Sans CJK SC / Liberation Sans 等本地可用字族做显式回退，重审字宽、缺字、行数和对比度。

最小调用示例（虚构的计时数据，只说明接口）。将本目录设为 S，另建工作目录。示例输入用自有标准 PowerPoint 主题演示，另存为 template.pptx。若本地已有 python-pptx 1.0.2，也可直接复制该包的 pptx/templates/default.pptx 为此文件，仅用其标准示例模板。模板需有标题页与双栏内容页；实际编号以 inspect 为准。示例只在这一步假设布局 1/4，标题 idx 0，副标题和左栏 1，右栏 2，页码 12。若不同，按清单调整 plan.json，缺页码槽可依模板规范用 box。

```sh
S=/skills/weekly-skill
mkdir -p /app/work/demo
cd /app/work/demo
cp "$S/example/plan.json" "$S/example/source.txt" .
# 在新示例目录中使用 python-pptx 1.0.2 的标准空白演示，或自行提供对应文件
python3 -c 'from pptx import Presentation; Presentation().save("template.pptx")'
python3 -B "$S/scripts/deck.py" inspect template.pptx inventory.json
python3 -B "$S/scripts/run.py" plan.json out/talk.pptx

```

示意输出（非正式案例）为 `out/talk.pptx` 两页，第二页含可编辑数据表和备注；`talk.evidence.json` 的 pages[1].evidence[0] 指向 source.txt 的 Table 1，派生值为 30−24=6 s；`talk.layout.json` 记录页码、继承与偏差；导出成功时有 `talk.pdf`、`talk-preview/page-*.png`；`talk.review.json` 汇总逐页核验。用 `review.py out/talk.pptx --pdf out/talk.pdf` 可核对独立导出件，须另记引擎及版本。正式任务应按原契约改文件名、写 result.json。

## 数据接口

`inspect 输入.pptx 清单.json` 同时给出版式、占位符、母版、主题字体及色值、原稿逐页正文、对象、关系路径和备注。layout 的键按文件尾号，不是 UI 序号。box 为页面百分数 [左,上,宽,高]，EMU 除以 12700 得 pt。继承框估算只到主母版同类型槽，非矩形、旋转、组合对象、复杂主题以原件渲染为准。原稿图像可用 Python zipfile 按 slides[].links 中的 ppt/media/... 读取，保留图像本体和原裁切含义；核验被隐藏的部分是否适合展示。

`build 计划.json 输出.pptx` 从目标母版重排全册。计划示例见 example。仅用于已展开的计划，含绑定时优先用 run.py。额外字段随计划归档，可加源文件哈希、难点和选择理由。顶层 template 指模板实际路径，expected_count 是含封面总页数，seconds 为时长上限。styles 按角色给默认属性。每页写 layout、claim、seconds、notes、evidence、uncertainty、items；evidence 每条最少 source（真实路径）、locator（章/表/图/行列），PDF 和 PPTX 声明 page（物理页从 1 起），可写 quote、calculation、panel、crop、tolerance 和支持的 claim_id。引文仅做同页归一化子串检查，不证明蕴含。角色名称自由，title/footer/folio/subtitle 自动比较同版式位置和样式。保留原页到新页、原始编号到展示编号双向映射。

每个 item 包含 role、idx 或 box，另选下列一种内容。实例属性覆盖 styles。idx 必须来自当前版式，每槽仅用一次。文字只给 idx 会保留几何继承。idx 与 box 并用时保留占位身份但覆盖框。缺少合适槽才用独立 box；记下原因。文本默认取消项目符号，bullet=true 使用继承列表。pt、bold、color（主题名或 #RRGGBB）、latin、ea、align（l/ctr/r）、anchor（t/ctr/b）可选。folio 自动写原生页码。图片等比居中，表格填框。allow_overlap 仅限有意重叠并说明原因。

```json
[
  {"role":"title","idx":0,"text":"研究问题"},
  {"role":"figure","idx":1,"image":"panel.png","alt":"原图号、面板和读图要点"},
  {"role":"caption","box":[6,80,85,7],"pt":14,"text":"原文图号与单位"},
  {"role":"data","idx":2,"table":[["组别","n"],["示例","5"]],"widths":[2,1],"pt":18},
  {"role":"chart","idx":3,"native":{"file":"start.pptx","page":2,"frame":1}}
]
```

以上为分散语法片段，不表示同一页。原生迁移的 frame 是指定页顶层 graphicFrame 从 1 起的序号，支持标准表和内嵌工作簿图表。检查数据缓存、公式、图例、主题和工作簿能否打开；特殊样式表、SmartArt、外链和活动对象不保证迁移。不要猜读曲线点值。原文只有图片时保留原图并说明可编辑边界；要求全可编辑时按原始数据重建并校对，数据缺失则如实标为部分完成。

## 从源值到演讲备注

正式执行阶段使用预装工具。Excel 引文使用标准库读取物理行列及存储的值，不重算公式或推断格式。示例的 source.txt 是虚构计时记录，plan.json 的两个来源值通过 `{{prior}}`、`{{current}}` 复用于表格与备注，`{{saving}}` 由十进制减法产生。

```json
{
  "bindings": {
    "prior": {"source":"source.txt","locator":"Table 1","quote":"Old 30 s.","value":"30"},
    "current": {"source":"source.txt","locator":"Table 1","quote":"New 24 s.","value":"24"},
    "saving": {"op":"-","args":["prior","current"],"unit":"s"}
  }
}
```

- `bindings` 可省略，放在顶层，先定义输入再定义派生值。`quote` 必须命中声明的来源页，`value` 按字符串保留精度，避免将 24 中的 4 当成独立值。多个数在同一句时，手工核对对象、条件和单位。计算参数为无单位数字字符串，明确同量纲后才计算。支持 +、-、*、/ 和 pct_change（从第一项变为第二项的相对变化百分数），`places` 使用十进制四舍五入。分母为零即停止。百分号和计量单位在文本中明确写出。误差、置信区间、有效数字和方向须另查。
- CSV 可用 `{"source":"runs.csv","locator":"New / Time (s)","cell":[3,2],"value":"24"}`，行列从 1 起并计入表头，TSV 中 `delimiter` 默认为制表符。PDF、PPTX 和 XLSX 的 quote 指向从 1 起的物理页、幻灯片或工作表，必须填 `page`。DOCX 提取段落，Excel 读取缓存结果，缺缓存不得猜算。表数据有合并单元、公式或多行时核对原件。图证即便无引文也要有位置和人工核查说明。
- 每页提供真实 evidence。若引用绑定值，展开器会补充直接及间接的值来源。`python3 -B "$S/scripts/evidence.py" plan.json ready.json` 可单独预检，不写 PPT。`*.check.json` 汇总引文命中、超时、未找到来源的数值等。数字扫描包括页主张、文本、表格与计划讲稿，图表 series 中的数值也会扫描，图片内文字和复杂组合公式需另核对。参考文献号、范围、计时、聚合表或百分号可能触发误报，逐条说明原因。不能用空引文、裁剪数字或降低精度清除告警。

## 局部修改与版本对照

整稿迁移中，顶层 `start` 指向原稿。输出页填 `"from_pages":[2,3],"change":"合并相同设置下的两组对照"`，新增页用空列表。删除旧页在顶层注明 `"removed":{"4":"与第 3 页重复且无新增数据"}`。同一旧页可拆到多页。`*.changes.json` 索引旧页到新页、原文与实稿、对象、备注、证据反向查找和被删除页。未解释的缺页会告警。

局部修订保留原文件。以示例的第一版为输入，新建 changes.json 即可演示小范围修改。

```json
{
  "start":"out/talk.pptx",
  "edits":[
    {"page":2,"id":3,"old":"Old","new":"Prior","reason":"统一表格术语"},
    {"page":2,"part":"notes","old":"first run","new":"prior run","reason":"同步讲稿"}
  ]
}
```

```sh
python3 -B "$S/scripts/edit.py" changes.json revision/talk.pptx
```

独立 edit.py 只写 PPTX 和 `*.diff.json`。要全流程复核，给 changes.json 增补 case_id、expected_count、seconds 以及 `pages`，每页至少有 role、claim、seconds、完整的更新后 notes、evidence、uncertainty，按需指定 layout 和 items。用 `run.py changes.json revision2/talk.pptx` 改稿与审查。若沿用旧版计划，要同时修正 items 和讲稿，防止拿旧预期检查新稿。

`id` 是 inspect 的顶层对象 id，并非占位符 idx。`page` 从 1 开始。可用 `start_sha256` 锁定底稿。指定片段在所在页或对象中必须唯一，按列表依次操作；不能跨段或覆盖自动字段。原生表格、文本框、已有备注支持同段跨 run 定位，替换文字采用首个 run 的样式，其余节点保留。复杂混合样式需缩小片段并复核。指定 cell 为一基行列可限定原生表格的非合并单元格。用 {"page":2,"part":"notes","sync":true,"reason":"同步本页证据"} 新增或同步整页讲稿并保留链接。替换一张未裁切的位图时写 page、id、old_sha256、image、alt、reason；旧媒体仍会保留，勿用于脱敏。签名包、宏、SmartArt、组合图的内部选择、增删页、修改图表引用及外链工作簿不适用此模式。文件中的旧缩略图不代表正式导出，以重新渲染为准。恢复时从未改动的原件和上一次计划再跑。

## 文件与运行边界

`run.py` 在指定 PPTX 旁原子保存每阶段已有的文件，写入时间、命令、脚本及产物摘要、检查请求、版式差异和来源。新一轮使用新目录，保留原始计划。运行记录中 seconds 从当次调用开始计时。直接执行 run.py 时会尝试 LibreOffice。渲染器缺失仍保留已生成稿件和错误记录；若改用另一引擎，先以 `--build-only` 构建，导出后在原命令上换成 `--pdf 实际文件.pdf`。此模式比对原计划、展开计划和成稿摘要，仍需核实 PDF 真由本版导出。若模板以 POTX 交付，按实际母版读取，成稿统一 PPTX。Office 旧格式先用副本转换。缺有效母版时先报告，只有任务允许才用替代主题，并标为部分完成。

正式输出按案例字段整理。可把 `*.changes.json` 中的 page、role、from_pages、change、expected_claim 和证据与 `*.review.json` 同页的 master、layout、export、flags 拼接，再补人工判定、修订原因和不确定性。图片、脚本日志及附加清单按案例许可保留。`contract.py` 对常用 required、properties、type 和数组约束作部分校验，装有 jsonschema 时可校验无外部引用的常规 JSON Schema。描述式字段与文件语义需要逐项人工比对。可在 case.json、result.json 后追加实际必交文件的相对路径，以 result.json 所在目录为根。例如 `python3 -B "$S/scripts/contract.py" /input/case.json /app/output/result.json deck.pptx deck.pdf`。若相邻有同名 review，程序还核对稿件、同名 PDF 和所列预览摘要。若人工整理了文件名或目录，应重新核验路径与摘要。

## 量化检查与修复

1. 先按模板的字体、留白、字号和强调色。文字过长先删重复解释、移细节至讲稿、换宽槽或双栏，再调整段间距。没有明确规范时可从标题 32、正文 22、图注 16 pt 起，以 2 pt 为阶梯，正文低于 18 或图注低于 14 应回到信息取舍。不是固定门槛。脚本按字符宽估算行数，只预警显式字号；未设字号的继承文本必须看最终渲染。用相对亮度比 (L亮+0.05)/(L暗+0.05) 辅助审查，普通文字优先达到 4.5，大字 3。图线除颜色外配文字、点型或线型。
2. `review.py extract source.pdf pages` 按物理页提取，`review.py crop source.pdf 5 32 90 530 420 fig.png` 用 PDF 左上角点坐标 x0 y0 x1 y1 输出 216 dpi 图。先定位原图边界，裁切工具会提示截断词与邻边文字。位图文字不能靠此判断，须看四边。无 PyMuPDF 时用 `pdftoppm -f 5 -l 5 -singlefile -r 216 -x 96 -y 270 -W 1494 -H 990 -png source.pdf fig`。扫描页可用 `tesseract fig.png stdout -l eng+chi_sim` 并回看字形。PNG/JPEG 不拉伸；矢量图若需光栅化，保存原矢量来源、比例和分辨率。检查最小标注和误差棒，必要时拆面板，禁止改变坐标尺度。
3. review 记录成品哈希、主题、页数、版式链、讲稿、图像摘要、文本、来源和跨页漂移。PyMuPDF 可追加坐标、最小字号、实际字体和图片框核查。Poppler 模式须另看文字边缘与图片。查看 pdffonts 的 emb、sub 和名称，与指定字体及主题比对。抽查标题和图例字形；字体替代不能只看 PDF 有文本就放行。若有两种引擎，各导出一次同尺寸图，逐页比较关键区域，避免将抗锯齿差误判为内容差。PNG 来源与 PDF 相同不算独立交叉验证。
4. 保存每页记录 `旧页/对象 → 新页/版式/idx → 证据 → 预期与容差 → 实测 → 偏差/动作 → 复测 → 未知项`。图号、单位与主张方向必须吻合，数值按原文精度，推导显示公式；视觉差可按模板容差或声明合理理由。自动检测重叠超过 1 pt、图片低于 120 ppi、图片框差约 4 pt 会提示，均需判读。检查 PDF 页数、每页标题与顺序、备注在 PPTX 中归属正确，讲稿不应误印进普通幻灯片 PDF。
5. 构建报错依页号修正未知 idx、超界框、损坏媒体或外链依赖；无适用版式时在最接近的版式用明确框并记录。导出使用独立用户配置，150 秒超时；返回 2 表示部分完成。检查工具是否存在、输入和输出路径、字体及日志，修正后重试一次或用可用的另一引擎。不得以手工画 PDF、源论文截图或旧版预览替代。脚本不自动断言科学结论、对比增益或正式通过。
6. 保留生成命令、脚本版本、源及最终哈希、渲染器和字体环境、运行秒数、标记页与返工页、失败记录。若有合法对照，固定输入、设备、检查口径和时限，同时报告分子分母、各页配对差值、失败数及无法比较项；无对照不估算提升。维护时仅在副本更新规则，以两种宽高比、缺槽、错误 PDF 和原生图表回归。
