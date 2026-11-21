# Security policy

This is a competition project (FinTechathon 2026) running a **simulated bank**: no real accounts, no real money. Demo tools and one-click demo accounts are on by default and must be switched off (`DEMO_TOOLS_ENABLED=false`) for any deployment with real customers.

## Reporting a problem

Please don't open a public issue. Use GitHub's private vulnerability reporting (the repository's Security tab → Report a vulnerability) if it is enabled, or contact the maintainers through the repository owner's GitHub profile. Say what you found and how to reproduce it. We aim to answer within a few days.

Especially welcome: any way to move money, approve a plan or change a tier without the customer's yes; any way for model output, a receipt or a chat message to reach a decision; anything that leaks account data to the model or to a chat channel.

## How the bank is defended

The full design and a self-assessment against the competition brief, with evidence and known risks, are in [docs/SECURITY.md](docs/SECURITY.md) ([中文](docs/SECURITY.zh.md)). In short: injection screening, a closed action catalogue with a strict schema, permission tiers from fixed rules, approvals bound to a hash of the exact details, PIN plus SMS code or a passkey for red steps, safety locks, an isolated analysis sandbox, replies written by code, and a hash-chained audit log.
