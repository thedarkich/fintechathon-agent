# Faster model configuration

The optional `deploy/fast-model.yml` profile selects `qwen3.8-flash` for the main,
fast and vision routes, with reasoning enabled and a 1,024-token thinking budget.
`LLM_THINKING_BUDGET` is configurable; the application default remains 2,048.
No financial calculation, wallet input, schema validation or approval rule changed.

## Local checks

Individual measurements on the same English Japan savings request:

| Configuration | Total response time |
| --- | ---: |
| Qwen3.7-Plus, 2,048 reasoning tokens | 53.5 s |
| Qwen3.8-Flash, 2,048 reasoning tokens | 19.5 s |
| Qwen3.8-Flash, 1,024 reasoning tokens | 17.3 s |

These are individual observations, not controlled benchmark averages or latency guarantees.
The generic `qwen-plus` alias failed the initial local check; the versioned Plus model succeeded.

Additional Flash checks with the smaller budget:

- Chinese Japan plan: 20.0 s; both deposit choices and account-based interpretation present.
- Higher monthly spending follow-up: 25.9 s; recorded spending unchanged, hypothetical headroom decreased by the requested amount.
- One-share suitability: 14.8 s with the initial wallet, 15.4 s after funds were earmarked through normal confirmed actions.
- The latter answer identified the resulting emergency-reserve gap and distinguished earmarked money from accessible cash.

All focused account-grounding assertions passed. The model planner, savings brief and wallet
adviser automated suites passed 54 tests; changed Python files passed Ruff and whitespace checks.
This does not establish identical quality on all prompts. The entire 15-prompt suite was not
rerun against this model during the speed comparison.

## Deployment

From `deploy/`, with the existing domain configuration:

```sh
docker compose -f docker-compose.yml -f fast-model.yml up -d --build
```

Include both files on future deployments to retain the profile. Provider credentials remain
in the existing untracked runtime configuration. Do not print or commit them.
