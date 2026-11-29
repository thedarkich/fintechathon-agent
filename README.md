<p align="center"><img src="frontend/src/assets/foxy-192.png" width="88" alt="Foxy · 小狐"></p>
<h1 align="center">小狐 · 中联银行 AI 助手</h1>
<p align="center">Team Callisto · FinTechathon 2026 · 国内 AI 赛道</p>
<p align="center">根据客户的收入、开销和目标规划储蓄，解释投资选择，并在客户确认后办理业务。</p>

**[▶ 观看小狐宣传片（48 秒）](https://thedarkich.github.io/fintechathon-agent/)**　从一句「明年去日本，帮我存一万」，看到小狐如何规划储蓄、核对转账并请家人确认。

## 决赛路演

| 材料 | 适合何时打开 |
|---|---|
| **[中文现场路演（PDF）](submission/decks/foxy-zh-live.pdf)** | 跟随现场演示，查看旅行储蓄方案、产品流程与验证结果。 |
| **[中文提交版（PDF）](submission/decks/foxy-zh-submission.pdf)** | 独立阅读，了解系统架构、授权机制与评测方法。 |
| [中文答辩问答](docs/QA.zh.md) | 按问题查阅账户数据的使用范围、风险控制和评测依据。 |

[完整提交材料](submission/README.md) · [英文路演（PDF）](submission/decks/foxy-en-live.pdf) · [English README](README.en.md)

## 一年后去日本，每月该存多少钱？

> 我打算一年后去日本，预算一万元，目前还没存钱。请根据我平时的收入和开销，帮我做个计划。

小狐查看工资入账、近期消费和已安排的支出，算出每月可留给旅行的钱。在演示账户中，**每月存 ¥834** 可以在 12 个月内攒够本金。假如每月结余不足，小狐会显示缺口和需要延长的时间。

客户可以在同一张图下比较两种选择。灵活存款适合每月从工资中存一点，旅行日期有变时可以取用；一年期定存需要今天就有足够的闲钱。点选方案后，银行 App 会显示金额和条款，供客户确认。

## 还可以问小狐什么？

| 客户想知道 | 小狐如何回答 |
|---|---|
| 英伟达适合我的账户吗？ | 结合价格趋势、风险测评、持仓集中度以及买入后的可用资金，说明支持和反对的依据。 |
| 我买的那一股去哪了？ | 打开「理财 → 总览 → 我的持仓」，可以看到股票或基金的名称、市值和占比。点股票名称可看行情。 |
| 上个月哪些支出最多？ | 根据本人账单分类，展示消费图表，支持继续追问指定日期或类别。 |
| 家人怎么协助确认大额付款？ | 在启用大额确认的守护关系中，家长先验证，家属再审阅待确认付款。 |
| 能在微信继续聊吗？ | 绑定小程序后即可查看小狐的回复和图表。需要确认的操作回到银行 App 办理。 |

<details>
<summary>演示账户买入一股英伟达后的持仓明细</summary>

![演示账户买入一股英伟达后的持仓明细](docs/img/screens/nvidia-holdings.png)

</details>

## 从建议到确认

通义千问理解客户的请求，并解释银行算出的数据。银行代码按分核算金额，校验可用资金、风险等级与权限，执行客户确认过的操作，并写入审计记录。演示使用模拟资金和合作券商，可在网页与原生微信小程序中体验。

[架构](docs/ARCHITECTURE.zh.md) · [安全设计](docs/SECURITY.zh.md) · [设计规范](docs/SPEC.md) · [微信小程序](miniprogram/README.md) · [提交材料](submission/README.md)

## 决赛版本的验证记录

| 后端测试 | 浏览器场景 | 微信技能接口检查 | 已注册操作 |
|---:|---:|---:|---:|
| 1,633 | 19 | 85 | 81 |

前三列记录 11 月 28 日版本的自动化检查。最后一列是操作目录的规模。模型评测单独记录，例如 11 月 21 日的通义千问评测通过了团队设计的 65 个多轮任务。 [CI](https://github.com/thedarkich/fintechathon-agent/actions/runs/46155116359) · [Qwen](docs/eval/report-judge-model.md)

## 开发者指南

<details>
<summary>本地启动、测试与部署</summary>

### 本地运行

**一键启动**：Windows 双击 `一键启动-Windows.bat`，macOS 双击 `一键启动-Mac.command`，Linux 运行 `bash scripts/start.sh`。它会建好 `.env`、构建网页、启动服务并打开浏览器，同时打印两个地址：电脑打开 `http://localhost:8000`，手机（连同一个 Wi-Fi）打开窗口里显示的 `http://192.168.x.x:8000`。手机上用短信验证码，通行密钥只在电脑上可用。需要 [uv](https://docs.astral.sh/uv/)（没有时脚本会询问是否安装）和 Node.js 20.19+ / 22.12+（只在第一次构建网页时用到）。可选参数：`--local`（只给本机用）、`--port 8100`、`--rebuild`。按 Ctrl+C 或关闭窗口即可停止。

手动启动：需要 Python 3.11 和 [uv](https://docs.astral.sh/uv/)，Node.js 20.19+ / 22.12+。

```bash
cd frontend && npm ci && npm run build
cd ../backend && uv sync
uv run uvicorn app.main:app --port 8000
```

打开 http://localhost:8000 后选择「打开演示银行」。本地可使用离线规划器；通义千问配置示例见 [.env.example](.env.example)。

### 运行检查

```bash
cd backend && uv run pytest -q
cd ../e2e && npm ci && npx playwright install chromium && npm test
cd .. && node miniprogram/scripts/check-skill.js
```

### 供自动化评测

用户看到的一切都能通过 API 拿到，脚本可以驱动和检查：

1. `POST /api/demo/start`，请求体 `{"lang": "zh"}`：开一个新的演示客户并设置会话 Cookie。每个 POST 都要带与主机一致的 `Origin` 请求头。
2. `POST /api/chat`，请求体 `{"message": "给妈妈转200", "lang": "zh"}`：返回消息和计划，包括每一步的操作、等级、规则、风险信号代码、状态和描述。
3. `POST /api/plans/{id}/approve`，带上计划的 `approval_hash`：确认需确认的计划；需验证的计划要先调用 `/sms`，再用交易密码（第 1 步返回的 `demo_pin`）和 `GET /api/phone`（模拟手机）里的验证码调用 `/verify`。
4. `GET /api/audit/verify`：检查审计链。

[backend/app/evals.py](backend/app/evals.py) 里的评测程序对每个用例都走同样的接口。

### 部署

一台主机，使用 Docker Compose 和 Caddy（自动 HTTPS）。把 `deploy/runtime.env.example` 复制为 `deploy/runtime.env` 并填写，然后：

```bash
cd deploy && DOMAIN=bank.example.org docker compose up -d --build
```

通行密钥需要 HTTPS，且 `PASSKEY_RP_ID` 要等于公开的主机名。给某个账户开通客服权限：`docker compose exec api python -m app.ops make-operator someone@example.com`。演示工具和一键演示账户默认开启；面向真实客户的部署请设置 `DEMO_TOOLS_ENABLED=false`。镜像构建默认从 `registry.npmmirror.com` 安装 npm 包（可用 `NPM_REGISTRY` 修改）。

</details>

## 参与贡献与安全

怎样运行检查、改动必须守住什么，见 [CONTRIBUTING.md](CONTRIBUTING.md)；报告安全问题见 [SECURITY.md](SECURITY.md)。安全设计本身在 [docs/SECURITY.zh.md](docs/SECURITY.zh.md)。

## 许可

MIT，见 [LICENSE](LICENSE)。
