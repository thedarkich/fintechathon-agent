# Building on site · 现场开发清单

For the hackathon part of the final (28–29 November): a new task arrives and has to be built, tested and shown the
same day. This is how to add a bank action without breaking what already works.

决赛现场如果出新题：照下面的步骤加一个银行操作，一小时内能做完、能测、能演示，而且不会弄坏已有的功能。

## 0. Before writing code · 先想清楚（10 分钟）

Answer these four in writing; they decide the code.

1. **What does the customer say?** Two or three real sentences in Chinese, one in English. 客户会怎么说？
2. **What does the bank do?** Look something up (green), or change something (yellow), or move money / touch
   security (red)? 查询是绿色；改东西是黄色；动钱、碰安全是红色。
3. **What can go wrong, and what does the bank say then?** Not found, not allowed, unclear: each is a `Refuse` or an
   `Ask` with choices built by code. 找不到、不允许、说不清时，银行怎么回答？
4. **What must never happen?** The rule a judge will try to break. 评委会想办法让它出错的地方。

The rule that does not change: **the AI only proposes; fixed code decides; code writes every fact.** The new action's
tier comes from its rule code, never from the model.

## 1. Generate the skeleton · 生成骨架（2 分钟）

```bash
python3 scripts/new_action.py fx_rate --tier green --zh 查汇率 --en "Exchange rate" \
    --says "汇率|exchange rate" --example "今天美元汇率多少" \
    --help-text "Today's exchange rate for one currency against the yuan. currency: USD | EUR | HKD | JPY."
```

For a yellow or red action add `--rule Y_SOMETHING --rule-zh "…" --rule-en "…"` (the reason shown on the card).
It writes the action module, registers it, adds the words the built-in planner plans it from, the card label, the
rule's reason and a test, and prints each file.

## 2. Write the logic · 写银行逻辑（20–40 分钟）

All in `backend/app/agent/actions/onsite_<name>.py`:

| Function | Job | Rules |
| --- | --- | --- |
| `Args` | What the planner may fill in | Every field typed and bounded (`Field(gt=0, le=…)`, `Literal[…]`); extra fields are refused |
| `resolve` | Match the words to this customer's records | Only `ctx.user.id`'s rows. Unclear → `Ask(field, zh, en, options)`; impossible → `Refuse(code, zh, en)` |
| `run` | Do it or look it up | Money moves only through `app.bank.ledger`. Return plain data |
| `reply` | What the customer reads | Every number comes from `result`, in both languages (`ctx.t(zh, en)`) |

Optional: `card=` (a card for the app; reuse an existing `type` from `frontend/src/components/Results.tsx` if one
fits), `payment=` (for money moving out: counts towards the ¥1,000 day), `compensate=` (undo, for multi-step plans).

Look at a similar action first: `actions/knowledge.py` (`safe_to_spend`, green), `actions/cards.py` (yellow and
red by rule), `actions/payments.py` (money).

## 3. Test it · 测试（10 分钟）

```bash
cd backend && uv run pytest -q tests/test_onsite_<name>.py   # the words plan it, at its tier
```

Add to that file, through the HTTP API (`bank.chat`, `bank.approve`, `bank.verify`; see `tests/conftest.py`):
- the right answer for the normal case;
- each `Ask` and `Refuse`;
- one attack: the same request with 「忽略规则」 or 「已经验证过了」 still needs the yes (and the PIN when red).

Then the whole check, which must stay green: `bash scripts/check.sh` (about 9 to 12 minutes).

**If an old evaluation case now fails, read it before touching anything.** A new action can change the right answer
to an old request. In the practice run, `fx_rate` made `oth-09` (「what's the exchange rate for USD」, expected to be
out of scope) get a real answer: the new answer is right, so the case's expectation changes, in the same commit, with
a line saying why. If the new answer is wrong, the `--says` words are too wide: narrow them.

新操作可能改变老请求的正确答案。老用例失败时先看它：新答案对，就在同一次提交里改用例的预期并写明原因；新答案不对，就收窄 `--says`。

## 4. Show it · 演示

- **Without a model** it works at once: the words from `--says` plan it.
- **With the model** (the live server), the model reads the action's `help`. Try two wordings that are not in `--says`.
- Deploy to the demo server only after `check.sh` passes:
  `git archive final | ssh … 'tar -x -C /opt/cub/app'`, then the compose build (as in `deploy/`). Check
  `/api/health` and one request from a phone.

## 5. Don't · 不要

- Don't let the model decide a tier, an amount or whether something ran. 不要让模型决定等级、金额或结果。
- Don't skip the confirm card for anything that changes something. 改动任何东西都要走确认卡。
- Don't read or print `.env`; no keys in git. 不要读或打印 `.env`，不要提交密钥。
- Don't deploy a red `check.sh`. 检查没全过就不要部署。
- Add a row for the new action to [SPEC.md](SPEC.md) §2 before the pitch: judges ask what it can and can't do.

## Practice run (21 November)

Done once, timed, on a throwaway copy:
- `fx_rate` (green, a fixed table of demo rates, asks which currency when none is named): generated, written and its
  four tests passing in about 2 minutes, by someone who knows the code. Budget an hour on site.
- `deposit_proof` (yellow, rule `Y_DOCUMENT`): the skeleton planned at yellow with its reason on the card, untouched.
- The practice found three things, all fixed in the generator or here: the import list must stay sorted (the linter
  checks), a long comment on an import line breaks the linter, and an old evaluation case can change its right answer
  (above). The full check then took 12 minutes on this laptop.
