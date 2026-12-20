# 从论文到学术汇报

一页讲清一个判断，也能从这一页找到论文中的具体证据。这个 Agent Skill 读取真实研究材料和 PowerPoint 模板，制作有讲稿的可编辑汇报，逐页检查导出并记录修订。

| 要做的事 | 从这里开始 |
|---|---|
| 让 Agent 处理一篇论文 | [Skill 入口](SKILL.md) |
| 安装、选版、定位图表、迁移或定点修改 | [运行手册](METHOD.md) |
| 查看完整输入格式 | [虚构短文](example/paper.txt) · [页计划](example/plan.json) |
| 了解方法和已测边界 | [设计与验证](SUBMISSION.md) |

## 用一组数据检验两种讲法

在本目录运行。先按手册准备 Python、python-pptx、PyMuPDF、LibreOffice 和中文字体。两个目标目录都应是新目录。

```sh
python3 -B example/demo.py /tmp/short-rehearsal
python3 -B example/paper_demo.py /tmp/pdf-rehearsal
```

短版第 3 页使用原生表格。PDF 版第 2 页保留原文示意图，第 4 页用原生柱图讲述同一组结果。对照 PDF 版的 `input/study.pdf`、`work/plan.json` 和 `out/talk.brief.md`，追踪一条从原表到演讲稿的证据。打开 `out/talk.pptx` 查看讲者备注与内嵌工作簿。

**可自行检查的示例问题**　把两行百分比互换，页面上的数字一个没少，结论是否还成立？运行下面的测试，查看脚本如何指出错误的行列。测试只操作内存中的副本。

```sh
python3 -B example/check_output.py /tmp/short-rehearsal/out/talk.pptx
python3 -B example/probe.py
```

教程使用虚构研究。真实案例请读全文、图注、补充材料与任务约束，给出本次研究的页序、证据和限制。
