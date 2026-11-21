# Contributing

This repository is exported from the `miniprogram/` folder of the main repository, [thedarkich/fintechathon-agent](https://github.com/thedarkich/fintechathon-agent), where the bank's backend and web app live. Make changes there, so the Mini Program and the bank's routes it calls change together; this repository is then updated from it.

## Before you send a change

1. Run the skill's contract check: `node scripts/check-skill.js` (in the main repository, `bash scripts/check.sh` runs it with the bank's tests).
2. After changing `agent/foxyBank/mcp.json`, regenerate the schemas: `node scripts/check-skill.js --write`.
3. Open the folder in WeChat DevTools and try the flow you changed against a local bank (see the README's quick start).

## Conventions

- Native WXML/WXSS/JS, no npm packages: DevTools must open the folder as it is.
- Every amount, balance and outcome shown comes from the bank's answer. The Mini Program never works one out.
- Anything that needs a yes goes to the bank app. The Mini Program never approves.
- Text is written for people: states in words, never by colour alone; icon buttons have labels.
- Never commit `project.private.config.json` (your own AppID settings) or any key.
