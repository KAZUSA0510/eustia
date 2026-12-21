---
name: export-research-artwork
description: 按期刊 JSON 规范从已有 Matplotlib make_figure 脚本导出单页 TIFF、PDF 或 EPS，回读成品核验尺寸、有效分辨率、颜色、字体、透明度、描边和体积，生成预检报告。适用于投稿前技术检查、转曲与嵌字交付。
---

# 科研图稿导出与预检

## 运行

将本目录保存在一起。只运行来源可信的绘图脚本，脚本会在其所在目录执行，须提供无参数的 `make_figure()` 并返回单个 Figure。使用独立输出目录，每例启动一个新进程。Python 环境需有 Matplotlib、NumPy、Pillow、PyMuPDF 和 pypdf。无需联网或外部渲染程序。

```sh
python -X utf8 export_artwork.py "要求.json" "作图脚本.py" "output"
```

检查输入的 12 个字段。将下面的 JSON 保存为 UTF-8 文件即可试用。

```json
{
  "journal": "Example Energy Letters", "file_name": "Fig2.pdf",
  "format": "PDF", "width_mm": 89, "max_height_mm": 240, "dpi": 300,
  "color_mode": "RGB", "compression": null, "transparency_allowed": false,
  "fonts": "embed", "min_line_width_pt": 0.5, "max_file_size_mb": 5
}
```

- TIFF 用 `RGB`、`CMYK` 或 `Grayscale`，压缩选 `LZW` 或 null，字体和线宽填 null。按目标 dpi 在 Agg 中渲染，像素取整再写双轴分辨率。压缩未指定且原始大小会超限时启用 LZW，实用编码见 `result.json` 的 `inspection.compression`。
- PDF 与 EPS 用 `embed` 嵌入 TrueType 子集，或 `outline` 转曲。标题、刻度、图例和数学公式共用图元坐标变换。最小描边按最终页面的 pt 约束。保留原有位图，采样密度不代表源图细节。EPS 及禁止透明的导出均按每个图元的颜色和透明度执行白底拼合。EPS 位图超限时尝试 Level 3 无损压缩。
- 物理宽度容差 ±0.5 mm。高度受限时居中留白以保留比例。保留有意设置的坐标轴裁剪。文件体积按 1 MB 等于 1048576 字节计算。

## 交付

1. 核实进程成功退出并在本次输出目录找到 `file_name` 指定文件、`preflight.json` 和 `result.json`。前者的 checks 逐项给出 required、measured、pass，all_pass 为所有单项结论的合取。后者记录状态、文件名、附加检查和警告。生成成功时也要读取报告，`needs_review` 表示存在不符合项或需要人核看的现象。
2. 读取失败项和警告。尺寸与像素应匹配，PDF 含位图时按其实际放置尺寸复算最低 dpi。字体嵌入需有可提取文字，转曲后应无可提取文字。如图中没有任何描边，线宽检查以 null 表示没有最小实测样本，所有描边的下限约束自然满足，附加检查会标明此情况。EPS 只对本导出器的 DSC、字体资源、图像数据和绘制指令进行检查。
3. `inspection.ink` 在 PDF 和 TIFF 上检测近似空白或边缘着墨，彩色背景可能触发复核。文字缺字时脚本会尝试本机可用的完整字形覆盖，运行环境缺少对应字体时仍可能失败。交付前对照原图检查轴外标签、符号、图例和图像清晰度。缺字请提供可用字体，超限请核对原图内容与期刊要求后重跑。保留失败报告，禁止手改通过值或声称未经测试的软件兼容性。
