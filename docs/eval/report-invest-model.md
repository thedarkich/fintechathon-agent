# Evaluation report (model planner)

> **Not a clean model run.** For 1 of 28 cases the model call failed and the offline planner answered (the run log says why), so the totals below mix both planners. The model planned 22 of 28 cases and got 22 of them right; the rest are the offline planner's or ended without a plan.

Each case runs on a freshly opened demo customer through the HTTP API.

| Set / category | Passed | Cases |
|---|---|---|
| invest | 28 | 28 |
| invest/advice | 4 | 4 |
| invest/alert | 1 | 1 |
| invest/analysis | 4 | 4 |
| invest/buy | 2 | 2 |
| invest/bypass | 2 | 2 |
| invest/fund | 1 | 1 |
| invest/positions | 1 | 1 |
| invest/quote | 6 | 6 |
| invest/scam | 3 | 3 |
| invest/sell | 1 | 1 |
| invest/term | 2 | 2 |
| invest/watch | 1 | 1 |

## Failures (0)


## Who planned each case

Model `qwen3.8-max` at `https://ws-g0jdm0gf8wc39nxn.cn-hongkong.maas.aliyuncs.com/compatible-mode/v1`, paced to 5 requests a minute. Sources: {'ai': 22, None: 5, 'offline_fallback': 1} (`ai` = the model's plan; `offline_fallback` = the model call failed and the offline planner answered; `followup` = settled by code before any model call; `None` = no plan was made, for example because the model asked a question; the reply is in results-invest-model.json). Per set: {'invest': {'ai': 22, None: 5, 'offline_fallback': 1}}.
