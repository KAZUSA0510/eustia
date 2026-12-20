# 计划与脚本

Python 3.9+。编排、SVG、映射与基础检查只用标准库。脚本不调用外部服务，生图在计划外按本例实际工具完成。以下两个示例可顺序运行，供理解接口，避免将示意内容带入正式图。

## 新增与重建

保存为 `plan.json`，运行 `python3 "$S/series.py" plan.json --out out --report work/build.json`。可将 `svg` 内联示意图换为实际的 `"file":"/input/…/icon.svg"`。一个计划可以放多张图。按契约指定文件名。要 PNG 才写 `png`。

```json
{
  "config": "style.json",
  "style": {
    "palette": {"ink":"#15354A", "water":"#007C91", "guide":"#517386"},
    "background": "#FFFFFF", "font_family": "DejaVu Sans", "font_size": 18,
    "font_weight": 500, "text_color": "$ink", "line_color": "$guide",
    "line_width": 2.2, "icon_size": 84, "margin": 22, "gap": 38, "label_gap": 10
  },
  "assets": {
    "A": {"svg":"<svg viewBox='0 0 60 60'><path fill='#00aaaa' d='M30 4 Q12 28 12 37 A18 18 0 0 0 48 37 Q48 28 30 4Z'/></svg>", "paint":{"#00aaaa":"$water"}},
    "B": {"svg":"<svg viewBox='0 0 60 60'><rect x='6' y='7' width='48' height='46' rx='5' fill='#D9F0F1' stroke='#15354A' stroke-width='2'/><path d='M15 39 L24 24 L33 33 L45 19' fill='none' stroke='#007C91' stroke-width='3'/></svg>"}
  },
  "stages": {
    "sample":{"asset":"A","label":"Sample"},
    "read":{"asset":"B","label":"Readout"}
  },
  "figures": [
    {
      "id":"F1", "size":[500,190], "direction":"LR", "chain":true,
      "nodes":[{"id":"s","stage":"sample"},{"id":"r","stage":"read"}],
      "expect":{"node_count":2,"asset_counts":{"A":1,"B":1},"node_assets":{"s":["A"],"r":["B"]},"stages":["sample","read"],"edges":[["s","r"]],"arrows":["end"],"labels":["Sample","Readout"]},
      "svg":"F1.svg", "png":"F1.png", "pixels":[1000,380]
    }
  ]
}
```

- 输入文件路径相对计划文件，也可用绝对路径。输出名相对 `--out`，不能越界或重复。`config` 默认 `series.json`，若只需图稿可设 `null`。`--report` 工作文件记录实际文件摘要与警告，放在交付目录外。使用干净目录，脚本不会删除旧文件。
- `assets` 用原素材 id 作键，值为文件路径或对象。支持本地 SVG、PNG、JPEG，位图原字节嵌入，JPEG 无 Pillow 时给 `pixels:[宽,高]`。可加 `source_id`、`origin`、`allowed_changes` 等可追溯信息。已核实的文件可给 `sha256` 防止误用。若授权改色，`paint` 只在这个矢量母版中替换指定色，常用十六进制、rgb、rgba 写法按含透明度的同值匹配。可在素材内设 `"paint_exclude":["legend"]` 跳过指定 id 的子树。继承色或共用渐变须先隔离，避免改动上级或共用定义连带影响数据区。复杂 CSS 先在工作副本中展开。提取独立图符可用 `{"file":"sheet.svg","fragment":"iconA","viewBox":[0,0,80,80]}`，确认所需的父层变换、依赖与继承外观均保留。
- `stages` 的值可简写为素材 id，或给 `asset`、默认 `label`、可选文字 `color`。同一节点有多个图标时用 `"assets":["A","A","B"]` 替代 `asset`，按顺序水平等分或给节点 `boxes` 指定各图标框。明确只有文字的阶段可用 `"assets":[]`。标签、实例数和图标数分别核对。
- 样式中的 `$键` 引用 `palette`，可在文字色、背景、连线、素材 paint 的目标色使用。可给 `line_cap`、`line_join`、`arrow_color`、`arrow_scale`（箭头框宽相对线宽的倍数）。请用具体数值，未填项为脚本的后备值。`mode` 默认 `inline`，实际图元按比例放入独立分组。`"mode":"use"` 则将同一图的同素材置于 defs，共用 use。选择契约支持的形式。交付 SVG 包含实例与素材的 data 属性，原图元才是可见内容。
- `size` 是 SVG 宽高。`pixels` 可给等比例整数宽高或单个输出宽度。`direction` 为 LR、RL、TB、BT，节点数组按流程顺序。自动排列适合等距流程。原稿已给定位时用 `"box":[左,上,宽,高]`、`"label_xy":[横坐标,基线]`，均为本图用户坐标。每实例可给 `label`、`svg_id` 和 `label_style`。文字换行用 `\n`，脚本生成 tspan，检查显示和拼接后的原文。
- 复杂多行、分支、循环用 `"direction":"free"`，每个节点都给框。只有指定 `chain:true` 才按序连线，否则列 `"edges":[["a","b"],{"from":"a","to":"c","d":"M 90 95 H 145 V 185 H 212","arrow":"end","dash":"5 3","color":"$guide","width":2}]`。普通同轴边自动避让图标，自定义折线、斜线、回边和跨标签线给精确 `d`。箭头可选 start/end/both/none。额外图注、分区名、边注在 `texts` 数组用 `{"text":"…","xy":[25,32],"size":20,"weight":600,"anchor":"start","color":"$ink"}`，默认居中。没有输入依据的文字不要添加。
- `expect` 只核对填入的字段。请先从原始案例独立登记 `node_assets`（每个实例 id 对应有序素材列表）、`asset_counts`、`stages`（流程顺序）、`labels`（SVG 文档顺序的 text 字符串）、`edges`（源、目标对）与 `arrows`（逐边箭头端）。只查总量无法发现两个节点互换素材。可加 `"node_labels":{"s":"Sample","r":"Readout"}` 核对标签与节点的绑定，多行文字用含换行的原字符串。脚本回读常见路径的端点，仍需看成图确认语义和留白。

## 增补或替换

在示例计划旁存下面的第二个计划，另用 `--out out2` 运行。`inherit` 载入上轮确认的样式、阶段和母版，旧映射不可悄悄覆盖。整组交付时，可以先在工作区试制，再将各图计划一并列入最终构建，用 `inherit` 读试制配置并省略已继承的 `assets`。可以增加新键。只生成本轮列出的图，不会自动复制旧文件。若要求整套交付，要包含旧图或保留已核实的旧稿。

```json
{
  "inherit":"out/style.json",
  "figures":[
    {"id":"F2","size":[250,580],"direction":"TB","chain":true,
     "nodes":[{"id":"p","stage":"sample","label":"Site 1"},{"id":"q","stage":"read"},{"id":"u","stage":"sample","label":"Site 2"}],
     "expect":{"asset_counts":{"A":2,"B":1},"node_count":3},
     "svg":"F2.svg","png":"F2.png"}
  ]
}
```

`assets` 保存来源摘要、几何与母版，`stages` 与 `asset_to_stage` 给出双向复用关系，`style` 保存精确值，`figures[].nodes` 记录实例。默认在配置内存储可完全复用的 `master_xml`。若要求配置简洁或限制嵌入，设 `"portable":false` 并确保原素材可再次按记录路径访问，或按契约导出独立素材。生成配置若与规定格式不符，在工作区显式转换，把实际使用的规则与映射放进指定文件，别直接改后缀。

## 已有 SVG 原位改绘

在第一份计划中把 `figures` 的一项换成如下结构，使用真实 id 和路径。先用 `scan.py` 和 XML 查清图标组与标签组的边界。

```json
{
  "id":"F3","source":"original.svg","direction":"RL",
  "rules":[{"select":".caption","count":2,"set":{"font-family":"DejaVu Sans","font-size":18,"fill":"#15354A"}}],
  "nodes":[{"id":"p","stage":"sample","slot":"rightIcon","box":[0,0,76,76],"label_ref":0,"label":"Sample"},
           {"id":"q","stage":"read","slot":"leftIcon","label_ref":1,"label":"Readout"}],
  "source_edges":[{"from":"p","to":"q","select":"#flow","arrow":"end"}],
  "protect":["flow"],
  "expect":{"node_count":2,"labels":["Sample","Readout"]},
  "svg":"F3.svg","png":"F3.png"
}
```

对应的最小 `original.svg` 示意如下。

```xml
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 150" width="400" height="150">
  <g id="rightIcon" transform="translate(265 18)"><circle cx="38" cy="38" r="30"/></g>
  <rect id="leftIcon" x="60" y="18" width="76" height="76"/>
  <path id="flow" d="M246 56H154m8-6-8 6 8 6" fill="none" stroke="#517386" stroke-width="2.2"/>
  <text class="caption" x="303" y="123" text-anchor="middle">Sample</text>
  <text class="caption" x="98" y="123" text-anchor="middle">Readout</text>
</svg>
```

- 补丁模式按槽位原地替换图标，画布、顺序、箭头、文字取自原图，`direction` 记录原方向。`slot` 是图标元素的 id，不含 #。矩形、圆形或有尺寸的 image/use 可自动取框，组要给变换前的局部框。保留槽位自身的 id、transform、clip-path、mask 等，需保留的其他属性放 `keep`。避免误选含科学文字的组。
- `rules` 可放在顶层 `style` 内作为共用规则，也可逐图指定。按 `#id`、`.class` 或单一元素名定位，`set` 为 SVG 展示属性的真实值，可引用 `$键`。尽量用精确选择器并给 `count`。原图有 CSS 时检查计算样式。`protect` 给出不能改动子树的 id 列表，校验其 XML，不替代像素对照。
- 原图节点可给 `label_ref`（text 的 id 或按文档顺序从零计数的 text 序号）和原文 `label`。用 `source_edges` 记录原有连线，非唯一选择器再加从零计的 `index`。若箭头是路径直接画出的，目检后明确给 `arrow`。`box` 属于槽位本地坐标，`canvas_box` 是常用 SVG 变换后的画布外接框。单轴布局按流程顺序列节点，非单调方向用 free。补丁模式的 `node_count` 是显式槽位数，未修改节点与未登记的边另行按原图清点。

## 导出和验证

PNG 自动探测 resvg_py、rsvg-convert、Inkscape、CairoSVG、Node sharp，也可用 `--renderer` 指定。单图可用 `python3 "$S/render.py" final.svg final.png --width 1800`。若本机只有其他工具，使用其真实渲染能力生成预览，检查输出，不能改扩展名代替转换。

`verify.py CASE OUT [--report 工作区报告] [--key 字段名] [--file 文件名]` 支持重复追加字段及必交文件，能检查简单的点路径与数组项。识别常见 required_fields、required_files、result_schema 等，安装 jsonschema 时校验受支持的本地 schema。未识别的描述、示例、条件、枚举语义、复杂嵌套、条数及额外文件限制按原文另查。报告中的哈希只针对原始构建，改稿后需重新构建或独立对照，不以旧报告担保新文件。

不同字段名、图号别名、逐图核对与未通过检查的处理方法见[逐图检查](checks.md)。
