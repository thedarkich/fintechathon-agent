# Security

This Mini Program is a competition demo (FinTechathon 2026) talking to a simulated bank. No real money moves.

## Reporting a problem

Please don't open a public issue for a security problem. Write to the maintainers through GitHub (the repository owner's profile), with what you found and how to reproduce it. We aim to answer within a few days.

## What the Mini Program can do, by design

- It holds one random token per link, which the bank stores only as a hash. Linking needs a one-time code that the bank app hands out only after the transaction PIN.
- With that token it can send messages, read its own masked answers and a plan's status, and unlink. It cannot approve, verify or reach any other part of the bank: every yes needs the bank app's own session, the plan's hash and the PIN or an SMS code.
- Card and account numbers are masked in every reply; the phone's position is sent only with a places search and never kept.
- The skill for WeChat's AI checks every call against its schema before it reaches the bank, and the bank checks it again. Under a safety lock every interface stops.

The bank's full security design and self-assessment are in the main repository: [docs/SECURITY.md](https://github.com/thedarkich/fintechathon-agent/blob/main/docs/SECURITY.md).
