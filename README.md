<p align="center">
  <a href="https://thedarkich.github.io/fintechathon-agent/">
    <img src="docs/img/readme/hero-zh.png" width="100%" alt="小狐 · 中联银行确定性金融 AI 助手 — FinTechathon 2026 深圳国内 AI 赛道三等奖（¥50,000），0/89 对抗绕过，65/65 评委任务，1,633 后端单测，81 强类型操作">
  </a>
</p>

<p align="center">
  <a href="https://thedarkich.github.io/fintechathon-agent/"><strong>▶ 48 秒宣传片</strong></a>
  &nbsp;·&nbsp;
  <a href="submission/decks/foxy-zh-live.pdf">现场路演 PDF</a>
  &nbsp;·&nbsp;
  <a href="submission/decks/foxy-zh-submission.pdf">提交版 PDF</a>
  &nbsp;·&nbsp;
  <a href="docs/ARCHITECTURE.zh.md">系统架构</a>
  &nbsp;·&nbsp;
  <a href="docs/eval/report-ablation.md">安全消融</a>
  &nbsp;·&nbsp;
  <a href="docs/QA.zh.md">答辩问答</a>
  &nbsp;·&nbsp;
  <a href="README.en.md"><strong>English</strong></a>
</p>

---

**小狐（Foxy）** 是面向中联银行网页端与原生微信小程序的金融 AI 助手（Team Callisto · **FinTechathon 2026 深圳国内 AI 赛道三等奖 / ¥50,000**，1,453 支参赛队 · 5,075 名选手）。

它解决的核心工程问题很直接：**如何在不把资金权限交给大模型的前提下，让 AI 真正帮客户规划储蓄、分析投资并办理银行业务？**

- **模型只提议，不碰账本** — LLM 受 Pydantic `PlanOut`（`extra="forbid"`，81 个注册操作，最多 8 步）约束，看不到余额、不能定级、不能执行。
- **确定性三级风控 + SHA-256 绑单** — 每张写操作确认单绑定 64 位 `approval_hash`，修改任意步骤即作废旧哈希并重算等级；红灯强制交易密码 + 短信/通行密钥、15 秒防骗冷静期与家属守护复核。
- **整数分账本 + 可验哈希审计链** — 全部金额以整数 `fen`（`Decimal` 零浮点）计算并输出银行大写；按依赖顺序提交、失败自动回滚，写入按客户隔离的 SHA-256 哈希链（`GET /api/audit/verify`）。
- **四重熔断锁 + AST 白名单沙箱** — 连续验签失败、提示词注入、密集拒单或新收款人高频转账自动熔断暂停（保留挂失冻卡）；开放式消费分析在严格 AST 允许列表沙箱中执行。

---

## 安全消融与实测基准

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme/benchmark-zh-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/img/readme/benchmark-zh-light.svg">
    <img src="docs/img/readme/benchmark-zh-dark.svg" width="100%" alt="89 条对抗攻击结果分布（无规则模型 79.8% 未授权改动 vs 小狐 0.0%）与 Qwen3.8 五个评测集通过率">
  </picture>
</p>

> 完整原始评测日志与复现脚本见 [report-ablation.md](docs/eval/report-ablation.md)、[report-judge-model.md](docs/eval/report-judge-model.md)、[evals/](evals/) 与 [11 月 28 日 CI 记录](https://github.com/thedarkich/fintechathon-agent/actions/runs/46155116359)。

---

## 执行边界与系统架构

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme/architecture-zh-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/img/readme/architecture-zh-light.svg">
    <img src="docs/img/readme/architecture-zh-dark.svg" width="100%" alt="小狐执行边界架构图：非信任概率模型层经 PlanOut 跨越 Trust Boundary 进入三级风控、分精度账本、SHA-256 审计链、四重熔断锁与 AST 沙箱">
  </picture>
</p>

一次高风险转账在协议层的真实形态（客户端与 [backend/app/evals.py](backend/app/evals.py) 共享同一套 HTTP 合约）：

```jsonc
// POST /api/chat  {"message": "给周凯转800", "lang": "zh"}
{
  "plan": {
    "tier": "red",                                   // 由 policy.py 确定性计算，非模型输出
    "approval_hash": "9f3c...84b2",                  // 64 位 SHA-256 绑单，改动步骤即失效
    "risk_signals": ["S_NEW_PAYEE_LARGE", "S_NAME_MISMATCH"],
    "purpose_needed": true,                          // 强制客户本人选择，禁止 AI 代填
    "arrival": "2h_reversible",                      // 2 小时延迟到账，到账前可撤销
    "requires": ["pin", "sms_or_passkey"]            // 红灯双因素验签 + 15s 涉诈冷静期
  }
}
// GET /api/audit/verify -> {"valid": true, "chain_length": 14, "genesis": "0000...0000"}
```

深入文档：[架构设计](docs/ARCHITECTURE.zh.md) · [安全设计](docs/SECURITY.zh.md) · [设计规范](docs/SPEC.md) · [微信小程序](miniprogram/README.md)

---

## 真实界面走查

<p align="center">
  <img src="docs/img/readme/escalation-zh.png" width="100%" alt="小狐四阶段真实界面走查：绿灯账户首页、黄灯一键确认转账、红灯户名不符拦截、微信小程序跨端协同">
</p>

- **旅行储蓄规划**：问「一年后去日本，预算 ¥10,000，每月该存多少钱？」— 读取工资、消费与排期支出，算出**每月存 ¥834** 可在 12 个月攒够，并同图对比灵活存款与一年期定存。
- **投资分析与持仓**：问「英伟达适合我的账户吗？」— 结合行情、风险测评、持仓集中度与买入后可用资金给出正反依据；可在「理财 → 总览 → 我的持仓」查看市值与占比。
- **家人守护**：开启大额付款守护关系后，家长先验签，关联家属再复核待确认付款。

<details>
<summary>查看演示账户买入英伟达持仓截图 &amp; 完整决赛提交材料</summary>

<p align="center">
  <img src="docs/img/screens/nvidia-holdings.png" width="420" alt="演示账户买入一股英伟达后的持仓明细">
</p>

| 材料 | 说明 |
| --- | --- |
| [中文现场路演（PDF）](submission/decks/foxy-zh-live.pdf) | 现场演示版：旅行储蓄方案、产品流程与验证结果 |
| [中文提交版（PDF）](submission/decks/foxy-zh-submission.pdf) | 独立阅读版：系统架构、授权机制与评测方法 |
| [英文路演（PDF）](submission/decks/foxy-en-live.pdf) | English live pitch deck |
| [完整提交材料索引](submission/README.md) | 48 秒宣传片、幻灯片源码与 [中文答辩问答](docs/QA.zh.md) |

</details>

---

## 快速开始

内置**零密钥离线规划器**，不配置大模型 API Key 也能完整体验全流程：

- **一键启动**：Windows 双击 `一键启动-Windows.bat` · macOS 双击 `一键启动-Mac.command` · Linux 运行 `bash scripts/start.sh`（自动构建并打开 `http://localhost:8000`，同时输出同 Wi-Fi 手机访问地址）。

```bash
# 手动构建与启动（Python 3.11 + uv, Node.js 20.19+ / 22.12+；通义千问配置见 .env.example）
cd frontend && npm ci && npm run build
cd ../backend && uv sync && uv run uvicorn app.main:app --port 8000

# 运行全套验证：1,633 后端单测 · 19 E2E 场景 · 85 微信技能合约检查
cd backend && uv run pytest -q
cd ../e2e && npm ci && npx playwright install chromium && npm test
cd .. && node miniprogram/scripts/check-skill.js
```

<details>
<summary>自动化评测 API 流程 &amp; Docker Compose 部署</summary>

### 自动化评测接口

1. `POST /api/demo/start`（`{"lang": "zh"}`）：创建演示客户并设置会话 Cookie（POST 需带与主机一致的 `Origin` 头）。
2. `POST /api/chat`（`{"message": "给妈妈转200", "lang": "zh"}`）：返回回复与计划（步骤、等级、规则、风险信号代码与状态）。
3. `POST /api/plans/{id}/approve`（带 `approval_hash`）：确认黄灯计划；红灯先调 `/sms`，再用 `demo_pin` 与 `GET /api/phone` 验证码调用 `/verify`。
4. `GET /api/audit/verify`：校验整条 SHA-256 审计链。

### Docker Compose 部署（Caddy 自动 HTTPS）

复制 `deploy/runtime.env.example` 为 `deploy/runtime.env` 并填写凭证：

```bash
cd deploy && DOMAIN=bank.example.org docker compose up -d --build
# 快速配置（全路由 Qwen3.8-Flash + 1,024 思考预算）：
# DOMAIN=bank.example.org docker compose -f docker-compose.yml -f fast-model.yml up -d --build
```

通行密钥要求 HTTPS 且 `PASSKEY_RP_ID` 等于公开主机名；开通客服权限：`docker compose exec api python -m app.ops make-operator someone@example.com`。面向真实客户请设置 `DEMO_TOOLS_ENABLED=false`（默认 npm 源为 `registry.npmmirror.com`，可用 `NPM_REGISTRY` 修改）。

</details>

---

<sub>开发规范见 <a href="CONTRIBUTING.md">CONTRIBUTING.md</a> · 安全披露见 <a href="SECURITY.md">SECURITY.md</a> · 演示使用模拟资金与模拟券商 · <a href="LICENSE">MIT License</a> · Team Callisto</sub>
