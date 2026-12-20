---
name: weekly-skill
description: "将论文、研究材料和已有学术演示稿迁移到指定 PowerPoint 母版，按受众、时长、页数和证据要求制作可编辑汇报，给出页级来源、讲者备注、真实导出和逐页偏差记录。Use for academic PPTX template adaptation, source-grounded slide editing and render QA."
---

# 学术演示稿模板迁移与证据核对

你负责阅读材料、作科学判断、选版、写作和目视复核。随附脚本负责读写结构和检测可量化的偏差。**先以本例 task.md 和原始 output_contract 确定成品，不能以示例或下列内部字段替代。** 所有命令在同一工作目录执行，若工具会话重置需重新设置 S、O 并 cd /app/work，逐步保存。不要依赖联网或安装额外软件。

## 1　确认任务与材料（约 0–120 秒）

```sh
S=/skills/weekly-skill/scripts
O=/app/output
mkdir -p /app/work "$O"
cd /app/work
python3 -B "$S/contract.py" /input/case.json > inputs.json
cat inputs.json
cat /input/case.json
find /input /app -name task.md -o -name resources.yaml
```

读真实 task.md、/input/case.json 全文和资源清单，包含嵌套说明。核实每个文件实际类型与作用。记录 case_id、输出字段及类型、要求路径、语言、听众已知知识、时长、确切页数（是否含封面/附录）、必须保留与必须修改项、图表和来源范围。若案例给模板和起始稿，**两者均打开**。区分目标样式、原稿内容、原论文的事实依据。按原字段先存诚实的阶段性 result.json，后续原子更新；不清楚的值按契约留空并说明。预留最后 180 秒做导出与修复；受限时先保全可编辑稿、证据和不确定性。

```sh
python3 -B "$S/deck.py" inspect "$TEMPLATE" template.json
python3 -B "$S/deck.py" inspect "$START" original.json
python3 -B "$S/review.py" extract "$PAPER" pages
```

上方大写输入变量先设为查到的真实绝对路径，每篇论文用不同的 pages 目录。无该输入则跳过相应命令，记录必需材料缺失。模板文件是 PPTX/POTX；旧格式在副本上用 soffice 转换，保留原件和转换记录。若只有外观图片，说明无法验证母版继承。按需要读 [操作说明](METHOD.md) 的对应段落，`example/plan.json` 仅供理解语法。

## 2　从证据到讲述（约 120–360 秒）

- 通读全文和必要附录，建立按原文件物理页码的索引，区别印刷页号。逐张查图、表、图注、方法、指标定义和局限，不能只读摘要或相信旧稿。多篇材料分别登记，按任务范围标出未用部分及理由。PDF 空页或乱码先渲染再 OCR，对照页面确认小数、负号、希腊字母和上下标。涉及图像、公式和双栏阅读顺序时直接核看原页。
- 写一张工作清单，对起始稿**每一页**标出旧页与对象、保留/改正/合并/移除原因、新页、论文定位、改前和改后。先解决与原论文冲突的数字和图号。整册迁移时顶层设 start，每页写 from_pages（旧页号数组）、change（理由），未沿用页在顶层 removed 按旧页号说明。针对明确要求给出逐项验收清单。从原稿移除、替换或重绘图表时在 visual_changes 按「旧页号/对象 id」写明理由和新位置。保留指定内容、原有署名和必要备注，不能以换皮为由丢失结论或反例。若要求在原件上局部修改，按 METHOD 的保留模式处理。
- 为每条科学主张保存短原文或表格单元、文件、页和章节/图表/子图、测量条件、分母、单位、推导和不确定性。多个数字分别对证。变动率与百分点分开，写明舍入位和可接受误差；缺分母不自行计算。原文、作者推断、你的解释分开。无支持则删去、降为待验证问题或说明不可判断。关键数值按示例用 bindings 和 {{变量名}} 从单元格或原文复用，comparison 检查差值和方向。单独核对每张图的分组、尺度、面板与正文编号。领域标签不作证据。
- 按听众从问题与动机进入方法和对照，用结果回答问题，最后界定适用条件和局限。页数少时合并相邻逻辑，禁止突破固定页数。每页只有一个能复述的主张；标题给出有条件的发现或问题，正文说明证据和范围，图注标明原图号、面板、单位和出处。封面指向题名与作者，结论指向支持它的结果。备注写出口头解释、看图顺序和承上启下的一句，用 seconds 记时，如果需要，在讲稿开头用如【45 秒】的形式标明本页时长，避免重复正文。核对总时长并按实读速度调整。

## 3　选版并生成（约 360–600 秒）

读取 inventory 的 masters、layouts 和 slides，检查固定装饰、保留区、颜色映射、主题中英文字体、占位符类型和边界。按角色选版，不假定版式编号。对候选版式先排除遮挡页眉、标记和图例的选项，再以继承位置最多、图文可读且留白均衡为准。优先让同类页共享母版和对应 idx，只有实际需要才覆盖几何或字号。把选择理由和例外写在页计划中。

优先采用最小可行计划。先看 [示例](example/plan.json)。在真实模板上，版式号和 idx 必须来自 inspect。若不限制某个版式，可令 layout 为 "auto" 并省略 idx，用 cover、subtitle、title、body、figure、data、chart、footer、folio 角色自动匹配。可用 layouts 数组限定允许的版式、reserve 列出必须避开的矩形区域。指定版式但需自动分配时加 fit=true。用下方的 layout.py 命令提前检查。遇到模板特有的样例页标识、背景、缺槽，见 METHOD 的“选版”一节。不要把含截图的模板页当母版。

为每页填 role、claim、seconds、notes、evidence、uncertainty。重排模式另填 layout、items，迁移图表时在 item 中加 series。有完整分组数据时也可用 chart 创建可编辑原生图和内嵌工作簿。有起始稿就写 start，仅定点改稿时另加 edits，逐页写修改后的主张与讲稿。将页计划存为 `plan.json`，含完整 evidence、讲稿及图表。若用 review.py crop 裁图，保留生成的 .crop.json，在 evidence 填同样的 page 和 crop 坐标并写清图号，图像 item 填 alt。图表优先从原稿迁移原生对象，或用原文数据生成原生表格；科研原图完整保留坐标轴、标尺与图例，配可编辑说明。不要将整页截图充当可编辑稿。检查装饰在母版、版式还是模板样例页，必要时补迁样例页独有且要求保留的元素。

```sh
D="$O/deck.pptx"   # 改为案例规定文件名
# 自动选版、样例页复用时可先查看布局清单，重试改用新文件名
python3 -B "$S/layout.py" plan.json slots.json
python3 -B "$S/run.py" plan.json "$D"
```

生成后立即保留阶段成果。首次使用未占用的成稿文件名。修订时把整套旧产物保存在工作区，避免旧 PDF 混入。重排会替换模板中的示意页。edits 模式可定点修改已有文字、替换单图、同步讲稿并核对其他部件。输出有真实版式链接、原生文字/表格、备注、逐页几何记录和证据计划。若已有自定义成稿，用 `review.py 成稿.pptx --plan 已展开的计划.json` 单独检查。

## 4　复核与交付（剩余时间）

- 先读 *.index.json 里的 flags、flagged_pages、source_visuals 和每页预览路径。按需追查 *.run.json 的阶段和状态、*.evidence.check.json 的标题与时长、*.changes.json 的旧页去向、*.verify.json 的成稿对象、*.layout.json 或 *.diff.json、*.review.json 的实际渲染。逐页与模板、起始稿、原始图和原文核对。检查每个结论的数字、图号、顺序和讲稿是否一致。对照 review.pages 中 objects 的实际框、PDF 区域与字体，查看 package 中图表的 worksheet_cells。预览依页序检查空白、遮挡、换行、对比度、字体替换、图片消失、页码、脚注、坐标轴及讲稿错页。逐页记录观察、偏差、修复和复查结论，即便没有偏差也保留定位。脚本通过不代表目视或科学审查通过。不能看图时用 PDF 坐标、嵌入字体、像素和内容对比补充，注明未目视。
- 把真实偏差和执行过的修复记入结果。例如只有内容双栏不足、标题完好时，保留标题槽，先压缩重复文字和挪动图注。不能靠统一缩小字号掩盖溢出。修订 plan 并**重新构建、导出、检查**。每次保留工作副本和变更原因，避免旧 PDF 与新稿混用。失败时区分缺材料、无法判定、执行失败，说明影响页、已采取措施和剩余风险。保留所有可用成果。任何失败都不要伪造完成状态。
- 将所需的原始输入标识、可复核来源、最终可编辑稿、真实预览、页级证据和版本偏差记录放入规定目录。若限制附加文件，把多余的工作文件放回 /app/work。可用 `python3 -B "$S/finish.py" /input/case.json "$D" mapping.json` 将案例专用字段映射到 @deck、@pdf、@pages 或逐页选择字段（见 METHOD）。已有草稿加 --replace-draft。若契约不同，直接按要求自行组织。按原 output_contract **逐字段**填充 `/app/output/result.json`，保留 case_id 原类型，包括每个嵌套要求、状态、主要结果、来源、局限、变更和实际相对路径。执行 `python3 -B "$S/contract.py" /input/case.json "$O/result.json"`，手工比对契约全文与文件存在性；候选键仅作提示。可在命令后追加实际必交文件的相对路径以核验文件和摘要。不要将示例、计划或检查报告直接改名作 result.json。
