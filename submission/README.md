# 决赛材料 · 中联银行小狐

Callisto 团队参加 FinTechathon 2026 国内 AI 赛道的路演与技术材料。

## 路演与答辩

| 材料 | 用途 |
|---|---|
| **[中文现场版（PDF）](decks/foxy-zh-live.pdf)** | 现场投屏，配合小狐的旅行储蓄规划和投资分析演示。 |
| **[中文提交版（PDF）](decks/foxy-zh-submission.pdf)** | 供评委独立阅读，含架构、安全设计和验证结果。 |
| [英文现场版（PDF）](decks/foxy-en-live.pdf) | 英文路演。 |
| [中文答辩问答](../docs/QA.zh.md) · [演示指南](../docs/DEMO_DAY.md) | 准备提问，排练现场流程。 |

## 技术与验证

- [项目首页](../README.md) · [English README](../README.en.md) · [项目简介](../docs/BRIEF.md)
- [中文技术文档](../docs/ARCHITECTURE.zh.md) · [架构图](../docs/img/architecture.svg) · [中文安全自评](../docs/SECURITY.zh.md)
- [后端测试](../backend/tests) · [评测用例](../evals) · [评测报告](../docs/eval)
- [视频脚本](../docs/DEMO.md) · [视频制作文件](video) · [部署配置](../deploy)

## 重新导出 PDF

三套演示文稿各有 17 页。[幻灯片源文件](slides)中，每套的 `deck.json` 定义顺序和字体，每页对应一个 HTML 文件；`<aside>` 中的演讲备注不进入 PDF。[图片索引](slides/images.json)记录共享素材。

```bash
cd backend && uv sync
uv run python ../submission/build_slides.py
uv run python ../submission/build_docs.py
```

导出工具使用 Chrome 或 Chromium，可通过 `CHROME` 指定浏览器路径。导出后检查字体加载结果：中文使用 Noto Sans SC，英文使用 DM Sans。幻灯片 PDF 和拼图在 `submission/pdf/`，技术文档 PDF 在 `submission/pdf/docs/`。检查版面后，将三份演示文稿分别更新到 [decks/](decks) 下的对应文件。
