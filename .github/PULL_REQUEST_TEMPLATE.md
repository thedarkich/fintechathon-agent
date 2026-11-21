## What this changes

<!-- One or two sentences: what a customer, an operator or a judge will see differently. -->

## How it was checked

- [ ] `bash scripts/check.sh` passes (ruff, tests and evaluation sets, web app build, skill contract, browser tests)
- [ ] A test covers the change, through the HTTP API where possible
- [ ] Customer-facing text is in Chinese and English

## The rule still holds

- [ ] The model still sees no account data and writes no amounts, balances or outcomes
- [ ] No step can run, and no tier can drop, without the fixed rules and the customer's yes
- [ ] No keys, PINs or `.env` values in the diff
