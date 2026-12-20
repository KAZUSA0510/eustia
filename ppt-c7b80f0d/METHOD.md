# 论文转学术汇报 · 运行手册

## 部署与最小调用

入口为 [SKILL.md](SKILL.md)。保留 scripts 和 example 的相对目录，输入只读，工作区可写。官方案例使用它指定的模板与起始稿，运行阶段不访问外部服务。OOXML、JSON、文本、CSV、DOCX、XLSX 的基础读写使用 Python 3.10+ 标准库。生成脚本不会替你判断研究主线。先由读过材料的 Agent 写页计划，再由脚本依照计划制作与核验文件。

| 功能 | 依赖与条件 |
|---|---|
| 实际放映版导出 | PATH 内 libreoffice 或 soffice，创建临时配置。本地测过 Windows LibreOffice 26.2.7.3 和 WPS 14.0 导出的 PDF。外部软件须单独导出并使用 --pdf。 |
| 原文、坐标与预览 | 优先 PyMuPDF。备选 Poppler 的 pdfinfo、pdftotext、pdftoppm 或 pdfplumber 0.11.9。不同工具的断行可能不同。像素对比需要 Pillow，有些读取路径只能检查文字和位置。 |
| 辅助核查 | pdffonts、fc-match 提供字体信息。Tesseract 需对应语言包。可用 jsonschema 4.x 复查简单独立模式，复杂引用仍要人工检查。 |
| 虚构教程 | 生成示例空模板用 python-pptx 1.0.2，PDF 教程另用 PyMuPDF。已有真实模板时无需 python-pptx。 |

自行管理的 Debian 系环境可用发行版的 libreoffice-impress、poppler-utils、fontconfig、fonts-noto-cjk，按需安装 tesseract-ocr、tesseract-ocr-eng、tesseract-ocr-chi-sim。Python 库来自 PyPI，分别按发行方许可使用。示例如下，离线测评环境使用已有工具。

```sh
python3 -m pip install python-pptx==1.0.2 'PyMuPDF>=1.24' 'jsonschema>=4' 'Pillow>=10'
# 以下从 Skill 根目录调用，在新的示例工作区中生成文件
python3 -B example/demo.py /tmp/short-rehearsal
python3 -B example/check_output.py /tmp/short-rehearsal/out/talk.pptx
python3 -B example/paper_demo.py /tmp/pdf-rehearsal
python3 -B example/probe.py
```

1. [短文](example/paper.txt)和[计划](example/plan.json)生成四页、100 秒示例。第 3 页原生表格给出 91% 和 82%，差 9 个百分点。check_output.py 用同一套声明核对成稿，在内存中改错数值、脚注和讲稿等七处，确认能发现每种错误，原件不变。
2. [PDF 教程](example/paper_demo.py)生成同题材的两页虚构英文论文、空模板及五页、125 秒中文演示。查看 input/study.pdf、work/plan.json、work/design.png.crop.json。演示第 2 页引用原文图 1，第 4 页从表 1 按行和列重绘带工作簿的柱图。两种示例都在全新目录运行，预期得到 out/talk.pptx、out/talk.pdf、out/talk-preview/、out/talk.brief.md、out/talk.index.json、out/result.json。示例默认保留 partial，未代做人工判断。可加 --build-only 先建稿，再从对应工作区按文末命令外部复核。
3. [probe.py](example/probe.py)用虚构片段检查单位、组别、比较方向等机制。可加 --json 记录路径，或 --engine 兼容的旧版根目录，对同一组输入做回归。未检出或误报时返回非零。

## 阅读证据

下文 S 为 scripts 绝对路径，在工作区运行。各文件位置以执行时当前目录解析，正式任务建议绝对路径。用 intake.py 建索引后，scan/编号/pNNN.txt 记录物理页或工作表的提取文本。TXT、Markdown、CSV、DOCX 各作为一个文本单元，DOCX 无可靠物理页时引用章节或表行。页和行均从 1 起。双栏、脚注、表格和公式必须核对原页，不能把相邻文本自动当成同一行。

```sh
python3 -B "$S/paper.py" read scan/index.json 002 1-3
python3 -B "$S/paper.py" find scan/index.json 'baseline|ablation' --source 002 --pages 2-6 -C 2
python3 -B "$S/paper.py" view "$PAPER" 3,6-7 original
# 仅对确有需要的扫描页，换新目录，按安装语言包选参数
python3 -B "$S/paper.py" view "$PAPER" 8 ocr --dpi 240 --ocr chi_sim+eng
# 假设核对过第 3 页并确认了如下边界，左上原点的 PDF pt，x0 y0 x1 y1
python3 -B "$S/paper.py" crop "$PAPER" 3 80 110 510 360 panel.png
```

view 输出 PNG、坐标 TSV 和元数据。裁图保留 .crop.json，在证据中同步 page 和 crop。检查 clipped_words 与 nearby_words，亲看坐标轴、刻度、条件、原图号与图例；缺文字层的图尤其要看。原图不能分解成数据，说明图片与文字各自可编辑范围。公式只有图像时同样定位，必要时按原文另提供可编辑的线性表达，避免误转下标。OCR 文本只作找页，不充当原 PDF 的直接引文。

## 页计划与来源绑定

参照 example/plan.json。sources 对应各科学材料文件。reading 按别名记录实际阅读的 pages（如 "1-5,8"）、范围、缺页和未采用原因，full_reading 为真时列出未确认页。已读不等于已引用。refs 每条给文件别名或实际路径、物理 page、locator 和短 quote；可用 lines=[起,止] 从提取文件回读引文，保证在同一软件版本复跑。定位原图时可给 crop 代替文本，手工核验并记录图号面板。kind 可用 question、method、measurement、theory、schematic、prior、hypothesis、interpretation、limitation 等。原始材料中每个关键信息有独立短引文，切勿将一整页放进 quote 为不相干的数背书。

每页 evidence 可为引用名数组或展开的证据对象。role 自定义并与 required_roles（若有）对应。claim_type 标明结论性质，result 或 measurement 需要测量依据，causal 需给 causal_basis，prior 给 attribution。时间均用秒，cue_time 自动添加口头计时标记，transition 附在 notes 后，来源和 uncertainty 另写入 PPTX 备注。根据听众改变论证粒度，别让标题、讲稿、图表互相矛盾。expect 可写页级必查项，供检查期望与观察对照。秒数估算只辅助排练。

绑定键用英文字母或下划线开头。按依赖顺序书写，支持查值与派生，不运行表达式。以下仅为语法示意。

```json
{
  "control":{"source":"rates.csv","cell":[2,2],"locator":"R2C2","group":"Control","header":"Rate (%)","unit":"%","metric":"Rate","condition":"test"},
  "treated":{"source":"rates.csv","cell":[3,2],"locator":"R3C2","group":"Treated","header":"Rate (%)","unit":"%","metric":"Rate","condition":"test"},
  "delta":{"op":"-","args":["treated","control"]},
  "relative":{"op":"pct_change","args":["control","treated"],"places":1}
}
```

表格默认首列组名、首行列名，可用 group_col 和 header_row 调整。CSV 默认逗号，TSV/XLSX 制表符。XLSX 填 page 指工作表序号，读取存储值，不重算公式与显示格式。PDF 或文本用 ref、原文 value 和紧邻的 group、unit，多个数时拆成只含对应一个观察的短句。摘要列出多个条件时不要牵强绑定。翻译后的组名和表头可设 display_group、display_header。不要把小数比例当百分数。+、-、*、/、pct_change 使用 Decimal。pct_change 按 (后−前)/前×100，百分数相减得到 pp。表内值与轴统一使用同一量纲。comparison 以 left、relation（>、< 或 =）、right 和可选 difference 核对顺序与大减小的未舍入差值。若两值指标、实验条件或分母定义不一致，先解释可比性。

### PDF 单元格、异文与页级验收

下面仅使用 PDF 教程的虚构输入。在 /tmp/pdf-rehearsal/work 中，令 S 指向 scripts。先看原页，随后用 `python3 -B "$S/grid.py" ../input/study.pdf 2 45 167 484 305` 打印坐标框中各行词语及其横向中心。相同的矩形给 grid，下面是计划节选。

```json
{
  "sources":{"main":"../input/study.pdf"},
  "refs":{"bare":{"source":"main","page":2,"locator":"Table 1, Bare","quote":"Bare 82 164","grid":[45,167,484,305],"kind":"measurement"}},
  "bindings":{"off":{"ref":"bare","group":"Bare","header":"Rate (%)","unit":"%","display_group":"裸机","value":"82"}}
}
```

grid 适合单行组名在首列且数值与列名近似居中的表，value 可省略，给出时须含原小数位。使用表头原文。数值在原页上的坐标见 bound_values 下的 context。共用表头单位要人工确认覆盖范围。多级列、脚注标记、区间、科学计数上下标、正负号拆分、图像表或歧义行应回到原页。必要时放原表局部与定位，另写经过确认的单元格和不确定性，避免强行匹配。仅当原文用 C 或 F 表示温度并已确认语境时，可在该绑定中写 display_unit 为 °C 或 °F，unit_note 给依据。保留原单位，无数值换算。

同一指标出现两个数时，每个来源各建一条直接绑定。示例顶层 `"conflicts":[{"topic":"主要终点","keys":["table","abstract"],"use":"unresolved","reason":"两处条件相同，文中未解释差异","pages":[4]}]`。use 也可填采用的键。把两个值、理由和影响放在相关页的 notes 或 uncertainty。仅在 metric、condition、group、unit 均有值且一致，并且原 header 相同时，脚本才尝试自动发现不同数值。其余冲突需主动登记。

页内 expect 写核查前已从原件确认的目标，尽量用独立文字和值。可用 visible、spoken、exclude、refs 数组及 objects 中的 title、table、image、chart 数量。例如 `"expect":{"visible":["9 个百分点"],"spoken":["164 张"],"exclude":["9% 增幅"],"objects":{"table":1},"refs":["bare","hood"]}`。分别检查重开的文字对象、备注讲述段、两者中的禁用语、对象数和页证据名。chart 内标签、图片内文字与语义须另看导出页。实际观察见 *.verify.json 和 *.index.json 各页 requirements。自定验收条件与平台评分依据分开记录。

### 锁定证据

```sh
python3 -B "$S/evidence.py" plan.json stage.json --content-only --pin locked.json
```

预检可在排版前运行。stage.check.json 记录疑点，locked.json 保留变量和源文件摘要，并把按行引用的原文一起保存。只把原计划或锁定计划传给 run.py，勿重用已展开的 stage.json。原件变动要重读并生成新计划。更换 PDF 读取器导致断行或栏序变化时，只在同一物理页能匹配原引文时重定位，检查 previous_lines 与 relocation。匹配失败就重新索引，对照原件改行号或采用更短且准确的引文。仅用原始行号而没有锁定时，必须沿用相同的提取文本。

## 从模板到成稿

先查看 scan/编号/deck.json 中的 masters、layouts、slides。版式键按实际文件，有的从 1 起；idx 用占位符原值，标题常是 0。**版式键、idx、页码和对象 id 不通用。** 自动匹配按内容类型、尺寸、保留区和阅读顺序选择版式，优先继承。可加 layouts 限定候选，或指定 layout 并用 fit=true 分配槽位。检查结果如下。

```sh
python3 -B "$S/deck.py" inspect "$TEMPLATE" template.json
python3 -B "$S/layout.py" plan.json slots.json
python3 -B "$S/evidence.py" plan.json expanded.json
python3 -B "$S/run.py" plan.json "$D"
```

每页如果有 items 就以它替代 title、body、visual、credit、folio 短写。单个 item 用 role（如 title、cover、body、data、figure、footer、folio）、可选 idx 与一类内容。样式可写在 item 或全局 styles 的同名角色中。文字可选 pt、bold、color（主题色如 dk2 或 #RRGGBB）、ea、latin、align（l/ctr/r）、anchor（t/ctr/b），有模板优先继承。folio 是原生页码域。box 与 reserve 用百分比 [左,上,宽,高]，reserve 是矩形数组。有标题和正文但放不下双栏时，优先找真实双栏版式；确需自定义，保留标题、页脚和主内容槽，按槽内尺寸拆出辅助框，在 layout_reason 中说明。用真实导出复验，避免把论文整页截图铺满页面。

若模板只有一个合适内容槽，且允许在槽内调整，在页或顶层填写 `"split":{"axis":"columns","share":0.47,"gap":3}`。也可用 rows。两项内容不预设 box，第二项不预设 idx。正常分配失败时，尝试第一项保留原槽，第二项在同一范围内新增对象。share 是第一项的比例，gap 用页面百分数。页脚与页码各自需要合适槽位，缺失时按授权另设明确的坐标或把来源写入讲稿。可用 space_after 设置段后磅值。min_pt 用于已有 PDF 字号信息的对象检查。字号不足或跨边界先压缩论点，移动解释到备注，保留读图必需标签。

| 对象 | 写法与核查 |
|---|---|
| 原图 | image 为 PNG/JPEG 路径，alt 为图号与说明，ref 关联证据。按比例完整放入。多图分别绑定，保留可编辑的图注。 |
| 数据表 | table 为带表头的矩形二维数组，widths 为列宽比例。合并大表前保留分母、单位、符号和必要脚注。 |
| 重绘 | chart 取 column、bar 或 line。names 为系列名数组，series 如 [[["A","{{x}}"],["B","{{y}}"]]]，axis 写指标与单位，category 可选，format 可用 0.0。所有系列类别及顺序相同，带工作簿。不可用等距类别轴替代非等距连续自变量。 |
| 原生迁移 | native 为 {"file":"start.pptx","page":2,"frame":1}，frame 是该页顶层 graphicFrame 顺序，非形状 id。附 series 检查图表。仅支持标准内嵌图表和表格，外链、宏、复杂组合对象另查。 |
| 样例页装饰 | sample 为 {"page":1,"keep":[8],"background":true} 时按 id 复用静态无文字图形、图片和背景。item 可用 sample_id 继承位置。整册构建会移除模板示例页，专用标记与许可声明要逐项检查。 |

若任务要求迁移原稿，将其作为 start，按目标模板重建。逐页 from_pages 填旧页号列表，change 写保留与改动依据，removed 按旧页号码给删除理由。visual_changes 按 “旧页号/对象id” 记录未原样保留的原图表去向。只做定点修改时，用原 start 和非空 edits 保留其他对象，pages 列出全部期望与原稿一致的备注。以下为 edits 的两条示例。

```json
[
  {"page":2,"id":5,"cell":[2,3],"old":"误写","new":"复核值","reason":"按指定原表校正"},
  {"page":2,"part":"notes","sync":true,"reason":"同步数字、讲稿与来源"}
]
```

替换须是同段唯一原文。去掉 cell 可替换普通文本。图片可用 page、id、old_sha256、image、alt、reason，限无复杂裁剪效果的普通图片。签名或含宏原稿需要可用的无宏副本。无法验证的动画、批注、图像内公式与字体嵌入需说明。文件加密不尝试解密，保留可用材料与缺失范围。

## 复核和交付

同一版本不要覆盖原件或已有输出。版本目录内的 .plan.json 是原计划，.evidence.json 是展开稿，.evidence.check.json 是证据与计时，.layout.json 或 .diff.json 是几何或编辑记录，.verify.json 回读结构、内容、备注、图表及数据簿，.changes.json 记原稿页去向、反向引用与 previous 差异，.run.json 记版本和阶段，.review.json 记实际预览、字体、表格与区域，.index.json 汇总各页与路径。核对前提是从同一工作目录运行。预览必须由本版 .pptx 实际导出，在核验前不要编辑源文件。--strict 会在待确认项返回 3，宜用于回归。普通模式即使有警告也可能返回 0，必须检查报告。

```sh
# 仅在外部另行导出时使用，记录真实版本
python3 -B "$S/run.py" plan.json "$D" --pdf "$O/talk.pdf" --pdf-engine "$ACTUAL_VERSION"
# 在工作区生成空白复核表。按每页真实导出和原件填写四项观察
python3 -B "$S/finish.py" "$C" "$D" --worksheet review.json
# 按本例字段写 mapping.json，填妥复核记录后再生成正式结果
python3 -B "$S/finish.py" "$C" "$D" mapping.json --review review.json --replace-draft
python3 -B "$S/contract.py" "$C" "$O/result.json" talk.pptx talk.pdf
```

先读 *.brief.md，按页检查主张、计时、讲稿、限制、证据与导出链接。review.json 保留 version、deck_sha256 和各页 preview_sha256。每页写 observation（实际所见）、evidence_check（原件对照）、action（处理）、remaining（未确认内容）。可填写未能观察及原因，切勿预签。完整程度由 review_pending 标出，不能据此判断记录真伪。--review 附加后再次整理要带同一版表。改稿另建新目录。--replace-draft 验证通过后将旧 result.json 备份到当前工作目录。以下为映射语法示例，请按案例补齐字段。

```json
{"case_id":"@case_id","main":"@deck","preview":"@pdf","status":"partial","record":{"$pages":{"slide":"@page.page","claim":"@page.claim","source":"@page.evidence","note":"@page.notes","limit":"@page.uncertainty","layout":"@page.layout","render":"@page.observed","tests":"@page.requirements","review":"@page.review"}}}
```

映射允许选择索引的顶层字段，如 @brief、@summary_pages、@version、@coverage、@renderer、@source_index、@revision，以及 $pages 内逐页字段。@@ 表示字面 @。@deck、@pdf 和 @brief 是相对文件名。若需绝对路径或其他结构，按原文直接写最终 JSON。若缺预览，finish.py 可能拒绝生成，保留诚实的手写部分结果和错误。自动通过只代表覆盖的可量化条件。实看所有页面、原图与标题语义，单列未确认的科学判断。

## 失败定位与维护

| 现象 | 处理 |
|---|---|
| 原文受保护、扫描件没有文字层、图中有公式 | 记录影响范围，能看的页按原图位置引用。无法确认的读数、公式及结论留空并说明。缺可用副本时请求授权原件。 |
| 页面上限与信息量冲突 | 先保留规定页、决定性证据和限制。合并背景或相邻方法，细节移入备注。显式记录删减去向。 |
| 缺少模板槽位、字体或渲染软件 | 先查 deck.json、字体替代和实际比例。改写或重排后重导，保留上版。无法导出就交实有源文件并说明预览未完成。 |
| PDF 数字还在但被图层遮住 | 对照 PNG、PDF 区域、原图裁片和 *.review.json。文字层、像素抽样和缩略对比可能遗漏小范围遮挡，透明图、曲线与字重需要实看。 |
| 结果字段或路径报错 | 用原 contract 检查名称、类型、嵌套和允许状态，保留 case_id 类型。若约定了特定附件名称，生成时就采用相应文件名。 |

维护时在新目录重跑两个示例和反例检查。固定输入、模板、版式、渲染器与字体，比较逐页讲稿、表格、图表工作簿、实际预览和待修页。记录机器、版本和人工干预，不把程序耗时当作端到端汇报制作时间。
