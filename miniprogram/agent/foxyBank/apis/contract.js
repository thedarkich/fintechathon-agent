// The contract, enforced: before an atomic interface runs, the arguments WeChat's AI filled in are checked against the
// inputSchema that mcp.json declares for it (schemas.js is generated from mcp.json; the repo check keeps the two equal).
// A wrong argument stops here with a plain reason, before any call to the bank. The bank checks everything again.
const SCHEMAS = require('./schemas')

function typeOf(v) {
  if (Array.isArray(v)) return 'array'
  if (v === null) return 'null'
  if (typeof v === 'number') return Number.isInteger(v) ? 'integer' : 'number'
  return typeof v
}

function fits(type, v) {
  const t = typeOf(v)
  return t === type || (type === 'number' && t === 'integer')
}

// the problems with one value, in words the model can act on
function check(schema, value, name, out) {
  if (schema.type && !fits(schema.type, value)) {
    out.push(`${name} 应为 ${schema.type}，收到的是 ${typeOf(value)}`)
    return
  }
  if (schema.enum && schema.enum.indexOf(value) < 0) out.push(`${name} 只能是 ${schema.enum.join(' / ')} 之一`)
  if (typeof value === 'number') {
    if (schema.minimum !== undefined && value < schema.minimum) out.push(`${name} 不能小于 ${schema.minimum}`)
    if (schema.maximum !== undefined && value > schema.maximum) out.push(`${name} 不能大于 ${schema.maximum}`)
    if (schema.exclusiveMinimum !== undefined && value <= schema.exclusiveMinimum) out.push(`${name} 必须大于 ${schema.exclusiveMinimum}`)
    if (schema.exclusiveMaximum !== undefined && value >= schema.exclusiveMaximum) out.push(`${name} 必须小于 ${schema.exclusiveMaximum}`)
  }
  if (typeof value === 'string') {
    if (schema.minLength !== undefined && value.length < schema.minLength) out.push(`${name} 不能为空`)
    if (schema.maxLength !== undefined && value.length > schema.maxLength) out.push(`${name} 最多 ${schema.maxLength} 个字`)
  }
  if (schema.type === 'object' && schema.properties) {
    for (const key of schema.required || []) {
      if (value[key] === undefined || value[key] === null || value[key] === '') out.push(`缺少必填参数 ${key}`)
    }
    for (const key of Object.keys(value)) {
      if (schema.properties[key] && value[key] !== undefined && value[key] !== null) check(schema.properties[key], value[key], key, out)
    }
  }
}

// [] when the arguments keep the contract; otherwise what is wrong with them
function problems(name, args) {
  const schema = SCHEMAS[name]
  if (!schema) return [`没有名为 ${name} 的原子接口`]
  const out = []
  check(schema, args === undefined || args === null ? {} : args, '参数', out)
  return out
}

module.exports = { problems }
