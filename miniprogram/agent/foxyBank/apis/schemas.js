// Generated from ../mcp.json by miniprogram/scripts/check-skill.js --write: do not edit by hand. The repo check
// fails when this and mcp.json differ, so the contract the middleware enforces is the one WeChat's AI reads.
module.exports = {
  "getAccountSummary": {
    "type": "object",
    "properties": {}
  },
  "getSpendingReport": {
    "type": "object",
    "properties": {
      "period": {
        "type": "string",
        "enum": [
          "month",
          "year"
        ],
        "description": "统计周期：month 为自然月，year 为自然年。用户说「今年」「去年」用 year；说「这个月」「上个月」或没说周期时用 month。"
      },
      "offset": {
        "type": "integer",
        "minimum": -24,
        "maximum": 0,
        "description": "相对本期的偏移：0 为本期，-1 为上一期（上个月或去年），-2 为再往前一期，最小 -24。用户没说是哪一期时填 0。"
      }
    }
  },
  "listPayees": {
    "type": "object",
    "properties": {}
  },
  "prepareTransfer": {
    "type": "object",
    "properties": {
      "payeeId": {
        "type": "string",
        "minLength": 1,
        "maxLength": 64,
        "description": "收款人唯一标识，取自 listPayees 返回的 payeeId 原值。不要从用户的称呼（如「我妈」）推断，也不要使用示例值；上下文没有可用的 payeeId 时，先调用 listPayees。"
      },
      "amountYuan": {
        "type": "number",
        "exclusiveMinimum": 0,
        "maximum": 1000000,
        "description": "转账金额，单位元，取用户明确说出的数额，例如用户说「转两百」填 200，说「1500.5 元」填 1500.5。不要四舍五入、不要换算外币；用户没说金额时不要调用本接口，先问用户。"
      },
      "memo": {
        "type": "string",
        "maxLength": 40,
        "description": "转账附言，最多 40 个字，只在用户主动说了用途或附言时填写，例如「房租」「生日快乐」。用户没提时不填。"
      }
    },
    "required": [
      "payeeId",
      "amountYuan"
    ]
  },
  "askFoxy": {
    "type": "object",
    "properties": {}
  },
  "linkBank": {
    "type": "object",
    "properties": {}
  }
}
