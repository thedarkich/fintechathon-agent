import type { AuditEntry, AuditLabels } from '../api/types'
import type { MarkKind } from '../components/Seal'
import { actionLabel } from './actions'
import { shortAddr } from './format'
import { CHANNELS } from './server'

type Lang = 'zh' | 'en'
export type AuditGroup = 'requests' | 'decisions' | 'actions' | 'security'

/** Each kind of audit entry: its seal, its name and the filter it belongs to. */
const KINDS: Record<string, { mark: MarkKind; zh: string; en: string; group: AuditGroup }> = {
  request: { mark: 'pending', zh: '收到请求', en: 'Request', group: 'requests' },
  places_search: { mark: 'query', zh: '搜索附近地点', en: 'Searched nearby places', group: 'requests' },
  skill_call: { mark: 'query', zh: '微信 AI 调用', en: 'WeChat AI call', group: 'requests' },
  desk_report: { mark: 'query', zh: 'AI 研判完整报告', en: 'AI view full report', group: 'requests' },
  plan_proposed: { mark: 'change', zh: '提出计划', en: 'Plan proposed', group: 'requests' },
  route_escalated: { mark: 'change', zh: '转交深度模型', en: 'Handed to the smart model', group: 'requests' },
  scam_answer: { mark: 'blocked', zh: '诈骗话术：只给提醒', en: 'Scam script: a warning only', group: 'security' },
  plan_rejected: { mark: 'refused', zh: '计划被拒', en: 'Plan rejected', group: 'security' },
  followup_error: { mark: 'change', zh: '追问未能承接', en: 'Follow-up not linked', group: 'requests' },
  followup_invalid: { mark: 'change', zh: '追问未能承接', en: 'Follow-up not linked', group: 'requests' },
  resolution: { mark: 'query', zh: '匹配记录', en: 'Matched to records', group: 'requests' },
  clarification: { mark: 'pending', zh: '追问细节', en: 'Asked a question', group: 'requests' },
  account_opened: { mark: 'done', zh: '开通账户', en: 'Account opened', group: 'security' },
  passkey_added: { mark: 'done', zh: '添加通行密钥', en: 'Passkey added', group: 'security' },
  demo_clock: { mark: 'change', zh: '演示：银行时钟前进', en: 'Demo: bank clock moved', group: 'actions' },
  demo_reset: { mark: 'change', zh: '演示：重置银行', en: 'Demo: bank reset', group: 'actions' },
  edited: { mark: 'change', zh: '修改步骤', en: 'Step edited', group: 'requests' },
  policy: { mark: 'change', zh: '规则判定', en: 'Rule decided', group: 'decisions' },
  purpose: { mark: 'change', zh: '选择用途', en: 'Purpose chosen', group: 'decisions' },
  approval_requested: { mark: 'pending', zh: '等待确认', en: 'Waiting for approval', group: 'decisions' },
  approved: { mark: 'done', zh: '已确认', en: 'Approved', group: 'decisions' },
  verified: { mark: 'done', zh: '已验证', en: 'Verified', group: 'decisions' },
  challenge_sent: { mark: 'pending', zh: '已发验证码', en: 'Code sent', group: 'decisions' },
  verification_failed: { mark: 'blocked', zh: '验证失败', en: 'Check failed', group: 'security' },
  cancelled: { mark: 'cancelled', zh: '已取消', en: 'Cancelled', group: 'decisions' },
  step_started: { mark: 'pending', zh: '开始执行', en: 'Step started', group: 'actions' },
  step_done: { mark: 'done', zh: '步骤完成', en: 'Step done', group: 'actions' },
  step_failed: { mark: 'refused', zh: '步骤未完成', en: 'Step failed', group: 'actions' },
  step_removed: { mark: 'change', zh: '从卡片上去掉一步', en: 'Step taken off the card', group: 'decisions' },
  compliance: { mark: 'query', zh: '合规检查', en: 'Compliance check', group: 'security' },
  step_unknown: { mark: 'pending', zh: '应答超时，按订单号查询', en: 'Timed out: looked up by order number', group: 'actions' },
  demo_fault: { mark: 'change', zh: '演示：模拟超时', en: 'Demo: timeout armed', group: 'actions' },
  compensated: { mark: 'undone', zh: '已撤销', en: 'Undone', group: 'actions' },
  scheduled_check: { mark: 'scheduled', zh: '预约复核', en: 'Scheduled re-check', group: 'actions' },
  scheduled_run: { mark: 'scheduled', zh: '预约执行', en: 'Scheduled run', group: 'actions' },
  sandbox_run: { mark: 'query', zh: '沙箱运行', en: 'Sandbox run', group: 'actions' },
  upload: { mark: 'query', zh: '读取小票', en: 'Receipt read', group: 'actions' },
  reserve_released: { mark: 'change', zh: '预留退回', en: 'Reserve returned', group: 'actions' },
  transfer: { mark: 'done', zh: '转账进度', en: 'Transfer stage', group: 'actions' },
  demo_transfer: { mark: 'change', zh: '演示：推进转账', en: 'Demo: transfer moved', group: 'actions' },
  notification: { mark: 'pending', zh: '提醒', en: 'Reminder', group: 'actions' },
  screening: { mark: 'flag', zh: '安全标记', en: 'Flagged', group: 'security' },
  lock: { mark: 'blocked', zh: '安全锁开启', en: 'Safety lock on', group: 'security' },
  unlock: { mark: 'change', zh: '安全锁解除', en: 'Safety lock lifted', group: 'security' },
  operator: { mark: 'change', zh: '人工客服', en: 'Operator', group: 'security' },
  model_unavailable: { mark: 'error', zh: '模型不可用', en: 'Model unavailable', group: 'security' },
  channel_linked: { mark: 'done', zh: '绑定聊天助手', en: 'Chat app linked', group: 'security' },
  channel_unlinked: { mark: 'change', zh: '解除聊天助手绑定', en: 'Chat app unlinked', group: 'security' },
  guardian_invited: { mark: 'pending', zh: '邀请家人守护', en: 'Family guardian invited', group: 'security' },
  guardian_linked: { mark: 'done', zh: '家人开始守护', en: 'Family guardian linked', group: 'security' },
  guardian_removed: { mark: 'change', zh: '结束家人守护', en: 'Family guardian ended', group: 'security' },
  guardian_alert: { mark: 'flag', zh: '已提醒家人', en: 'Family told', group: 'security' },
  guardian_action: { mark: 'blocked', zh: '家人采取保护措施', en: 'Family protected the account', group: 'security' },
  guardian_consent: { mark: 'change', zh: '家人守护权限', en: 'Family guardian permission', group: 'security' },
  guardian_bills_viewed: { mark: 'query', zh: '家人查看账单', en: 'Family viewed your bills', group: 'security' },
  guardian_confirm_requested: { mark: 'pending', zh: '等家人确认大额转账', en: 'Large payment sent to family to confirm', group: 'security' },
  guardian_confirm_expired: { mark: 'cancelled', zh: '家人未及时确认，已取消', en: 'Family didn’t answer: cancelled', group: 'security' },
  guardian_confirm_withdrawn: { mark: 'cancelled', zh: '你在家人确认前取消', en: 'You cancelled before your family answered', group: 'security' },
  scam_check: { mark: 'query', zh: '拍照查诈骗', en: 'Photo scam check', group: 'security' },
}

// 亲情守护: who the family member is, and what an alert or a step of theirs was about
const FAMILY: Record<string, [string, string]> = {
  儿子: ['儿子', 'son'], 女儿: ['女儿', 'daughter'], 配偶: ['配偶', 'partner'], 老伴: ['老伴', 'partner'],
  孙子: ['孙子', 'grandson'], 孙女: ['孙女', 'granddaughter'], 家人: ['家人', 'family member'],
}
const ALERT: Record<string, [string, string]> = {
  scam: ['遇到诈骗话术', 'a scam script'], photo_scam: ['照片里的诈骗消息', 'a scam message in a photo'],
  risky_payment: ['一笔有风险的付款', 'a risky payment'], delayed_transfer: ['一笔延迟到账的转账', 'a delayed transfer'],
  lock: ['安全锁开启', 'a safety lock'], confirm_request: ['一笔等TA确认的大额转账', 'a large payment for them to confirm'],
}
const GUARD_STEP: Record<string, [string, string]> = {
  freeze: ['冻结了银行卡', 'froze the cards'], cancel: ['撤销了一笔转账', 'stopped a transfer'],
  pause: ['暂停了小狐付款', 'paused payments through Foxy'],
  approve: ['同意了你的大额转账', 'approved your large payment'], reject: ['拒绝了你的大额转账', 'declined your large payment'],
}
const CONSENT: Record<string, [string, string]> = { bills: ['查看账单', 'seeing your bills'], confirm: ['确认大额转账', 'confirming large payments'] }
const VERDICT: Record<string, [string, string]> = {
  scam: ['判断为诈骗', 'judged a scam'], caution: ['有链接，提醒小心', 'a link: told to be careful'],
  ok: ['没看到常见诈骗说法', 'no common scam signs'], unread: ['看不清图里的字', "couldn't read the text"],
}

export const auditKind = (kind: string) => KINDS[kind] ?? { mark: 'change' as MarkKind, zh: kind, en: kind, group: 'actions' as const }

// where a request came from, when not the app itself: '微信：', 'WeChat: '
const CHANNEL: Record<string, [string, string]> = Object.fromEntries(
  Object.entries(CHANNELS).map(([kind, [zh, en]]) => [kind, [`${zh}：`, `${en.replace(/^the /, '')}: `]]))
// the Mini Program skill's interfaces (miniprogram/agent/foxyBank/mcp.json), in the customer's words
const SKILL_WORDS: Record<string, [string, string]> = {
  getAccountSummary: ['查余额', 'read balances'], getSpendingReport: ['看支出', 'read spending'], listPayees: ['看收款人', 'read payees'],
  prepareTransfer: ['准备转账', 'prepare a transfer'], askFoxy: ['问小狐', 'ask Foxy'], linkBank: ['绑定银行', 'link the bank'],
}

// the words the app uses elsewhere for the same things (the tier tags, the verify dialog)
const TIER: Record<string, [string, string]> = { green: ['直接办', 'Done right away'], yellow: ['需确认', 'Needs your OK'], red: ['需验证', 'Needs PIN + code'] }
const APPROVED: Record<string, [string, string]> = {
  confirm: ['你点了确认', 'You tapped Confirm'], sms: ['你输入了交易密码和短信验证码', 'You entered your PIN and an SMS code'],
  passkey: ['你输入了交易密码并用了通行密钥', 'You entered your PIN and used a passkey'],
}
const VERIFIED: Record<string, [string, string]> = { sms: ['交易密码和短信验证码都正确', 'PIN and SMS code both correct'], passkey: ['交易密码和通行密钥都通过', 'PIN and passkey both passed'] }
const FAILED: Record<string, [string, string]> = { pin: ['交易密码错误', 'Wrong PIN'], sms: ['短信验证码错误', 'Wrong SMS code'], passkey: ['通行密钥未通过', 'Passkey check failed'] }
const SOURCE: Record<string, [string, string]> = {
  ai: ['AI 模型', 'AI model'], rules: ['银行规则直接识别', 'Bank rules, word for word'], offline: ['规则规划器', 'Rules planner'],
  offline_fallback: ['规则规划器（AI 暂不可用）', 'Rules planner (AI unavailable)'], followup: ['承接上文', 'Follow-up'], screen: ['App 页面', 'App screen'],
}
const OPERATOR: Record<string, [string, string]> = {
  escalated: ['转给人工客服', 'Handed to bank staff'], reply: ['客服回复了你', 'Bank staff replied'],
  released: ['客服把对话交还给助手', 'Bank staff handed the chat back'], cancelled_plan: ['客服停止了这个计划', 'Bank staff stopped this plan'],
}

/**
 * What an entry records, in plain words, and the codes it holds as written (for reviewers, who can match a rule code
 * such as R_LARGE_PAYMENT to the tier table). Code meanings come from the bank (`labels`), so they match the confirm
 * cards.
 */
export function describeAudit(e: AuditEntry, labels: AuditLabels | undefined, lang: Lang): { text: string; codes: string } {
  const d = e.data as Record<string, unknown>
  const zh = lang === 'zh'
  const tr = (en: string, cn: string) => (zh ? cn : en)
  const pick = (pair: [string, string] | undefined, fallback: string) => (pair ? pair[zh ? 0 : 1] : fallback)
  const s = (v: unknown) => (v === undefined || v === null ? '' : String(v))
  const list = (v: unknown) => (Array.isArray(v) ? v.map(String) : [])
  const word = (kind: string, code: unknown) => pick(labels?.[kind]?.[s(code)], s(code))
  const step = (id: unknown) => (/^s\d+$/.test(s(id)) ? tr(`Step ${s(id).slice(1)}`, `第 ${s(id).slice(1)} 步`) : s(id))
  // the bank's texts are written to stand alone: in an English list, later ones start in lower case ("…; over ¥500…")
  const join = (parts: string[]) => parts.filter(Boolean)
    .map((p, i) => (!zh && i > 0 && /^[A-Z][a-z]/.test(p) ? p[0].toLowerCase() + p.slice(1) : p)).join(zh ? '；' : '; ')
  const money = (fen: unknown) => `¥${(Number(fen) / 100).toFixed(2)}`
  const decision = () => {
    const signals = list(d.signals)
    const why = join([word('rule', d.rule), ...signals.map((x) => word('signal', x)), d.blocked_by ? word('lock', d.blocked_by) : ''])
    return {
      text: `${d.step ? `${step(d.step)} · ` : ''}${pick(TIER[s(d.tier)], s(d.tier))}${why ? (zh ? '：' : ': ') + why : ''}${d.recheck ? tr(' (checked again before running)', '（执行前复核）') : ''}`,
      codes: [s(d.step), s(d.tier), s(d.rule), signals.join(', '), d.blocked_by ? s(d.blocked_by) : ''].filter(Boolean).join(' · '),
    }
  }

  switch (e.kind) {
    case 'request': return { text: `${pick(CHANNEL[s(d.channel)], '')}“${s(d.text)}”`, codes: d.trace ? s(d.trace) : '' }
    // WeChat's own AI (the Mini Program's skill) used one of its interfaces, or a Mini Program page read the same data;
    // the trace id follows one call of the AI's
    case 'skill_call': return { text: `${pick(CHANNEL[s(d.channel)], '')}${pick(SKILL_WORDS[s(d.interface)], s(d.interface))}`, codes: [s(d.interface), d.trace ? s(d.trace) : ''].filter(Boolean).join(' · ') }
    // 完整报告 on 行情: the desk's report written into a new chat, no model call
    case 'desk_report': return { text: `${s(d.name)} ${s(d.symbol)}`, codes: s(d.symbol) }
    case 'plan_proposed': {
      const actions = ((d.plan as { steps?: { action: string }[] } | undefined)?.steps ?? []).map((x) => x.action)
      const errors = list(d.errors)
      // two models (backend app/agent/router.py): which one planned, and the rules' reasons for choosing it
      const routed = d.route as { tier?: string; escalated?: boolean; why?: string[] } | undefined
      const route = !routed?.tier ? '' : routed.escalated ? tr('quick → smart model', '快速→深度模型')
        : routed.tier === 'quick' ? tr('quick model', '快速模型') : tr('smart model', '深度模型')
      const why = list(routed?.why)
      return {
        text: `${pick(SOURCE[s(d.source)], s(d.source))}${d.model ? ` (${s(d.model)}${route ? `, ${route}` : ''})` : ''}${zh ? '：' : ': '}${actions.map((a) => actionLabel(a, lang)).join(' → ') || tr('no steps', '无步骤')}`,
        codes: `${s(d.source)}: ${actions.join(' → ') || '—'}${errors.length ? ` · ${errors.join(', ')}` : ''}${why.length ? ` · ${why.join(', ')}` : ''}`,
      }
    }
    case 'scam_answer': return { text: tr('The request read like a scam script, so the bank answered with a warning and looked nothing up', '请求像诈骗话术，银行只给出防骗提醒，不查询也不办理'), codes: list(d.flags).join(', ') }
    case 'route_escalated': return { text: tr("The quick model's plan needed more judgement, so the smart model planned it", '快速模型的计划需要更多判断，交给深度模型重新规划'), codes: list(d.why).join(', ') }
    case 'plan_rejected': return { text: tr("It failed the bank's checks and was not used", '没有通过银行的校验，没有使用'), codes: list(d.errors).join(', ') }
    case 'followup_error': case 'followup_invalid':
      return { text: tr('The message was read on its own instead', '改为单独理解这句话'), codes: d.error ? s(d.error) : list(d.errors).join(', ') }
    case 'policy': case 'scheduled_check': return decision()
    case 'purpose': return { text: `${step(d.step)} · ${tr('what it is for', '用途')}${zh ? '：' : ': '}${word('purpose', d.purpose)}`, codes: `${s(d.step)} · ${s(d.purpose)}` }
    case 'resolution': case 'step_started': case 'step_done': case 'step_failed': case 'compensated':
      return { text: `${step(d.step)} · ${actionLabel(s(d.action), lang)}`, codes: `${s(d.step)} · ${s(d.action)}${d.code ? ` · ${s(d.code)}` : ''}` }
    case 'compliance': {
      const rows = Array.isArray(d.checks) ? (d.checks as { code: string; ok: boolean }[]) : []
      const bad = rows.filter((c) => !c.ok).map((c) => c.code)
      return { text: bad.length ? tr(`failed: ${bad.join(', ')}`, `未通过：${bad.join('、')}`) : tr(`all ${rows.length} passed`, `${rows.length} 项全部通过`), codes: rows.map((c) => c.code).join(' · ') }
    }
    case 'step_removed':
      return { text: `${step(d.step)}${list(d.with).length ? tr(` (and ${list(d.with).join(', ')}, which depended on it)`, `（连同依赖它的 ${list(d.with).join('、')}）`) : ''}`, codes: s(d.step) }
    case 'step_unknown':
      return { text: `${step(d.step)} · ${d.found ? tr('the bank had made it: not sent again', '银行已经办成，没有重复提交') : tr('the bank never got it: no money moved', '银行没有收到，钱没有动')}`, codes: `${s(d.step)} · ${s(d.request)}` }
    case 'clarification':
      return { text: `${step(d.step)} · ${d.answered ? tr('your answer was used', '已用上你的回答') : tr('asked you for a detail', '向你询问细节')}`, codes: `${s(d.step)} · ${s(d.field)}` }
    case 'edited': return { text: `${step(d.step)} · ${tr('details changed before approval', '确认前修改了内容')}`, codes: `${s(d.step)} · ${list(d.fields).join(', ')}` }
    case 'approval_requested': return { text: `${pick(TIER[s(d.tier)], s(d.tier))} · ${list(d.steps).map(step).join(zh ? '、' : ', ')}`, codes: `${s(d.tier)} · ${list(d.steps).join(', ')}` }
    case 'approved': return { text: pick(APPROVED[s(d.method)], s(d.method)), codes: `${s(d.tier)} · ${s(d.method)}` }
    case 'verified': return { text: pick(VERIFIED[s(d.method)], s(d.method)), codes: s(d.method) }
    case 'verification_failed': return { text: pick(FAILED[s(d.factor)], s(d.factor)), codes: s(d.factor) }
    case 'challenge_sent': return { text: tr(`SMS code sent to ${s(d.phone)}`, `短信验证码已发到 ${s(d.phone)}`), codes: '' }
    case 'screening': return { text: join(list(d.flags).map((x) => word('flag', x))), codes: list(d.flags).join(', ') }
    case 'lock': return { text: word('lock', d.reason), codes: `${s(d.scope)} · ${s(d.reason)}` }
    case 'unlock': return { text: d.by === 'operator' ? tr('Lifted by bank staff', '由客服解除') : tr('Lifted after you verified', '你验证身份后解除'), codes: `${s(d.scope)} · ${s(d.reason)} · ${s(d.by)}` }
    case 'transfer':
      return {
        text: [word('status', d.status), word('route', d.route), word('arrival', d.arrival), money(d.fen), d.reason ? word('return', d.reason) : ''].filter(Boolean).join(' · '),
        codes: [s(d.status), s(d.route), s(d.arrival), s(d.reason)].filter(Boolean).join(' · '),
      }
    case 'scheduled_run': return { text: tr(`${money(d.fen)} sent as scheduled`, `已按预约转出 ${money(d.fen)}`), codes: '' }
    case 'reserve_released': return { text: tr('The unused money set aside went back to your account', '没用完的预留资金已退回账户'), codes: '' }
    case 'sandbox_run':
      return { text: d.error ? tr('The analysis code was stopped in the sandbox', '分析代码在沙箱里被拦下') : tr(`The analysis code ran in the sandbox (${s(d.ms)} ms)`, `分析代码在沙箱里运行（${s(d.ms)} 毫秒）`),
        codes: `${shortAddr(s(d.code_hash), 8, 6)}${d.error ? ` · ${s(d.error)}` : ''}` }
    case 'upload': {
      const flags = list(d.flags)
      const read = d.read_by === 'model' ? tr('read by the AI model', '由 AI 模型读取') : tr('read by the rules', '由规则读取')
      return { text: join([`${d.kind === 'pdf' ? 'PDF' : tr('Photo', '照片')} ${read}`, ...flags.map((x) => word('flag', x))]), codes: [s(d.kind), s(d.read_by), flags.join(', ')].filter(Boolean).join(' · ') }
    }
    case 'cancelled': return { text: `${tr('stopped', '停止')} ${s(d.stopped)} · ${tr('undone', '撤销')} ${s(d.compensated)}`, codes: '' }
    case 'operator': return { text: pick(OPERATOR[s(d.event)], s(d.event)), codes: '' }
    case 'model_unavailable': return { text: tr("The AI model didn't answer; the rules planner answered instead", 'AI 模型没有回应，改由规则规划器回答'), codes: s(d.error) }
    case 'channel_linked': return { text: d.channel === 'wecom' ? tr(`WeCom account ${s(d.openid)}`, `企业微信账号 ${s(d.openid)}`) : tr(`WeChat ID ${s(d.openid)}`, `微信号 ${s(d.openid)}`), codes: '' }
    case 'channel_unlinked': return { text: d.channel === 'wecom' ? tr('This WeCom account can no longer reach the account', '这个企业微信不能再访问账户') : tr('This WeChat can no longer reach the account', '这个微信不能再访问账户'), codes: '' }
    case 'guardian_invited': case 'guardian_linked': return { text: pick(FAMILY[s(d.label)], s(d.label)), codes: '' }
    case 'guardian_removed': return { text: `${pick(FAMILY[s(d.label)], s(d.label))} · ${d.by === 'guardian' ? tr('ended by them', '由家人结束') : tr('ended by you', '由你结束')}`, codes: '' }
    case 'guardian_alert': return { text: tr(`Your family was told about ${pick(ALERT[s(d.kind)], s(d.kind))}`, `已告诉家人：${pick(ALERT[s(d.kind)], s(d.kind))}`), codes: s(d.kind) }
    case 'guardian_action': return { text: `${pick(FAMILY[s(d.guardian)], s(d.guardian))}${zh ? '' : ' '}${pick(GUARD_STEP[s(d.action)], s(d.action))}`, codes: s(d.action) }
    case 'guardian_consent': return { text: `${pick(FAMILY[s(d.label)], s(d.label))} · ${pick(CONSENT[s(d.what)], s(d.what))} · ${d.on ? tr('allowed', '已开启') : tr('turned off', '已关闭')}`, codes: '' }
    case 'guardian_bills_viewed': return { text: `${pick(FAMILY[s(d.label)], s(d.label))} · ${s(d.month)}`, codes: '' }
    case 'guardian_confirm_requested': case 'guardian_confirm_expired': return { text: money(d.fen), codes: '' }
    case 'scam_check': return { text: pick(VERDICT[s(d.level)], s(d.level)), codes: [s(d.level), ...list(d.flags), s(d.read_by)].filter(Boolean).join(' · ') }
    case 'passkey_added': return { text: s(d.label), codes: '' }
    case 'notification': {
      const [kind, , extra] = s(d.key).split(':')
      const names: Record<string, [string, string]> = {
        birthday: ['生日提醒', 'Birthday reminder'], anomaly: ['可疑交易提醒', 'Unusual transaction alert'],
        collection: ['AA 收款通知', 'Split bill update'], declined: ['交易被拒通知', 'Declined payment notice'],
        plan: ['计划通知', 'Plan update'], renewal: ['续费提醒', 'Renewal reminder'],
        scheduled: ['预约转账通知', 'Scheduled transfer notice'], transfer: ['转账通知', 'Transfer update'],
      }
      const name = pick(names[kind], kind)
      return { text: kind === 'birthday' && extra ? `${name} · ${extra}` : name, codes: '' }
    }
    case 'demo_transfer': return { text: d.outcome === 'return' ? tr('the payee bank returns it', '对方银行退回') : tr('cleared now', '立即清算'), codes: '' }
    case 'demo_clock': {
      const hours = Math.round(Number(d.advanced_seconds) / 3600)
      return { text: hours % 24 === 0 ? tr(`${hours / 24} day(s) forward`, `前进 ${hours / 24} 天`) : tr(`${hours} hour(s) forward`, `前进 ${hours} 小时`), codes: '' }
    }
    case 'demo_reset': return { text: tr('Every simulated record back to the start', '所有模拟数据回到初始状态'), codes: '' }
    case 'demo_fault': return { text: d.kind === 'lost_answer' ? tr('the next transfer\'s answer is lost', '下一笔转账的应答丢失') : d.kind === 'lost_request' ? tr('the next transfer never reaches the bank', '下一笔转账送不到银行') : tr('turned off', '已关闭'), codes: '' }
    case 'account_opened': return { text: d.demo ? tr('demo account with its own simulated bank', '演示账户，自带模拟银行') : tr('simulated bank opened', '模拟银行已开通'), codes: '' }
    default: return { text: '', codes: JSON.stringify(d).slice(0, 140) }
  }
}
