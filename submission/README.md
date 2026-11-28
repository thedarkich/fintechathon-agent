# FinTechathon finals · Team Callisto

[中文现场版](decks/foxy-zh-live.pdf) · [中文提交版](decks/foxy-zh-submission.pdf) · [English pitch](decks/foxy-en-live.pdf) · [Presenter guide](../docs/PITCH.md)

Materials for the finals presentation and technical review.

| Required | Where |
|---|---|
| 技术文档: architecture diagram, algorithms, security design | [docs/ARCHITECTURE.zh.md](../docs/ARCHITECTURE.zh.md) ([English](../docs/ARCHITECTURE.md)) with [docs/img/architecture.svg](../docs/img/architecture.svg); [docs/SECURITY.zh.md](../docs/SECURITY.zh.md) |
| 答辩 PPT: a talk of at most 10 minutes | [slides/](slides): `zh-submission` (more text, for reading), `zh-live` (for presenting), `en-live`; 17 slides each, with presenter notes |
| 源代码: README, repository, deployment guide, tests | [README.zh.md](../README.zh.md) / [README.md](../README.md), [deploy/](../deploy), [backend/tests](../backend/tests), [evals/](../evals) |
| 安全自评: permission tiers, known risks | [docs/SECURITY.zh.md](../docs/SECURITY.zh.md) §2.1 (tiers) and §四 (known risks) |
| 演示视频 (optional): at most 5 minutes | script: [docs/DEMO.md](../docs/DEMO.md); two narrated explainers, phone (3:37) and PC (3:54), are made from [video/](video) (recorders, captions, narration, music, edit) |

## Build the PDFs

```bash
cd backend && uv sync
uv run python ../submission/build_slides.py   # the three decks, one slide per page, and a contact sheet each -> submission/pdf/
uv run python ../submission/build_docs.py     # README, 技术文档, 安全自评, Chinese and English -> submission/pdf/docs/
```

Both need Chrome or Chromium (set `CHROME` to its path if they don't find one). Fonts come from Google Fonts: each line
the scripts print says which fonts loaded. The Chinese PDFs need **Noto Sans SC** in that list (the English deck DM
Sans); without it Chinese falls back to whatever the machine has, or to empty boxes. `submission/pdf/` is git-ignored.

The reviewed PDFs in `decks/` are the editions linked from the project homepage. After checking a new export, copy the English live, Chinese live and Chinese submission PDFs to their corresponding `foxy-*.pdf` filenames there.

## The slide files

Each edition has a `deck.json` for the slide order and fonts, and one HTML file per slide. Presenter notes live in each slide’s `<aside>` and are excluded from the PDF. Shared images are indexed in [images.json](slides/images.json).

The team, Callisto, and its four members with their roles and schools are on the cover, team and closing slides of all
three decks. The 200-character project brief for the registration system is [docs/BRIEF.md](../docs/BRIEF.md).
