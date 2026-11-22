import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ApiError, errorText, guardianCall, type GuardianAlert, type GuardianLinked, type GuardianState } from '../api/client'
import { useLang } from '../i18n'
import { Badge } from './bits'
import { Icon } from './Icon'

/** This tab's storage, which may be missing: the panel works without it (the link lasts until the tab closes). */
function stored(key: string): GuardianLinked | null {
  try { return JSON.parse(sessionStorage.getItem(key) ?? 'null') } catch { return null }
}
function keep(key: string, value: GuardianLinked | null) {
  try { if (value) sessionStorage.setItem(key, JSON.stringify(value)); else sessionStorage.removeItem(key) } catch { /* storage unavailable */ }
}

const WARD_LABELS: [string, string][] = [['妈妈', 'Mom'], ['爸爸', 'Dad'], ['奶奶', 'Grandma'], ['爷爷', 'Grandpa'], ['家人', 'Family']]
const FAMILY_EN: Record<string, string> = { 儿子: 'son', 女儿: 'daughter', 配偶: 'partner', 老伴: 'partner', 孙子: 'grandson', 孙女: 'granddaughter', 家人: 'family' }
const MARK: Record<string, string> = { scam: '⚠️', photo_scam: '📷', risky_payment: '💸', delayed_transfer: '⏳', lock: '🔒' }
const RED = new Set(['scam', 'photo_scam', 'delayed_transfer'])

function when(at: string, zh: boolean) {
  const d = new Date(at)
  if (Number.isNaN(d.getTime())) return at.slice(0, 16).replace('T', ' ')
  const time = d.toLocaleTimeString(zh ? 'zh-CN' : 'en-GB', { hour: '2-digit', minute: '2-digit' })
  return d.toDateString() === new Date().toDateString() ? `${zh ? '今天' : 'Today'} ${time}` : `${d.toLocaleDateString(zh ? 'zh-CN' : 'en-GB')} ${time}`
}

/**
 * 亲情守护, the family member's side, simulated on the site: the same Mini Program page a son or daughter has on their
 * own phone (miniprogram/pages/guardian), with only the guardian token. Here one person can play both phones: the
 * parent's chat on the left, the family phone here. It can never see a balance, approve or move money.
 */
export function FamilyPhone({ userId, offered }: { userId?: string; offered?: string | null }) {
  const { tr, lang } = useLang()
  const zh = lang === 'zh'
  const key = `ba_guardian_${userId}`
  const [linked, setLinked] = useState<GuardianLinked | null>(() => stored(key))
  const [code, setCode] = useState('')
  const [wardLabel, setWardLabel] = useState('妈妈')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [toast, setToast] = useState('')
  const seen = useRef<Set<string> | null>(null)
  const [fresh, setFresh] = useState<string[]>([])

  useEffect(() => { if (offered) { setCode(offered); setMessage('') } }, [offered])

  const feed = useQuery({
    queryKey: ['guardian-alerts', linked?.token, lang],
    queryFn: () => guardianCall<{ state: GuardianState; items: GuardianAlert[] }>(linked!.token, 'GET', '/alerts', lang),
    enabled: !!linked, refetchInterval: 3000, retry: false,
  })
  // the parent ended it in their bank app: this phone forgets the link
  useEffect(() => {
    if (feed.error instanceof ApiError && feed.error.code === 'NOT_GUARDIAN') { keep(key, null); setLinked(null) }
  }, [feed.error, key])
  // a new alert since the last look is marked, as the phone would buzz
  useEffect(() => {
    const items = feed.data?.items
    if (!items) return
    if (seen.current) {
      const added = items.filter((a) => !seen.current!.has(a.id) && !a.handled).map((a) => a.id)
      if (added.length) setFresh(added)
    }
    seen.current = new Set(items.map((a) => a.id))
  }, [feed.data])

  async function link(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setMessage('')
    try {
      const out = await guardianCall<GuardianLinked>('', 'POST', '/link', lang, { code, ward_label: wardLabel })
      keep(key, out); setLinked(out); setCode(''); seen.current = null
    } catch (err) {
      setMessage(errorText(err, lang)); setCode('')
    } finally {
      setBusy(false)
    }
  }

  async function act(action: 'freeze' | 'pause' | 'cancel', alertId?: string) {
    if (!linked) return
    const ask = {
      freeze: tr('Freeze all of their cards now? They can unfreeze in the bank app.', '现在冻结TA的所有卡吗？TA可以在银行 App 里解冻。'),
      pause: tr('Pause payments through Foxy? They can still ask and check balances; only they can lift it, with their PIN and an SMS code.',
        '暂停小狐付款吗？TA还能查余额、问问题；只能由TA用交易密码和短信验证码解除。'),
      cancel: tr('Stop this transfer? The money goes back to their account.', '撤销这笔转账吗？钱会退回TA的账户。'),
    }[action]
    if (!window.confirm(ask)) return
    setBusy(true); setMessage('')
    try {
      const out = await guardianCall<{ text: string }>(linked.token, 'POST', '/act', lang, { action, ...(alertId ? { alert_id: alertId } : {}) })
      setToast(out.text); setTimeout(() => setToast(''), 3500)
      void feed.refetch()
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setBusy(false)
    }
  }

  async function unlink() {
    if (!linked || !window.confirm(tr('Stop watching over them? A new code from their bank app is needed to start again.', '结束守护吗？之后需要TA在银行 App 里重新生成守护码。'))) return
    await guardianCall(linked.token, 'POST', '/unlink', lang, {}).catch(() => null)
    keep(key, null); setLinked(null)
  }

  const state = feed.data?.state
  const items = feed.data?.items ?? []
  const who = linked ? (zh ? linked.label : FAMILY_EN[linked.label] ?? 'family') : ''
  return (
    <section aria-label={tr('Family member’s phone (simulated)', '家人的手机（模拟）')} data-testid="family-phone"
      className="overflow-hidden rounded-[28px] border border-[var(--rule)] bg-[var(--card)] shadow-[0_12px_40px_var(--shadow)]">
      <header className="flex items-center gap-2 border-b border-[var(--rule)] px-4 py-3">
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-[var(--action)] text-[var(--action-ink)]"><Icon name="users" size={15} /></span>
        <p className="flex-1 font-semibold">{tr('Family guardian · your family member’s phone', '亲情守护 · 家人的手机')}</p>
        <Badge tone="grey">{tr('Simulated', '模拟')}</Badge>
      </header>

      {!linked ? (
        <form onSubmit={link} className="space-y-3 bg-paper2 p-4">
          <p className="text-sm">{tr('Play the son or daughter here. Watch over a parent: get an alert the moment a scam reaches them, and protect their account with one tap.',
            '在这里扮演儿女，守护父母：一有诈骗苗头马上收到提醒，一键保护TA的账户。')}</p>
          <ol className="space-y-1 text-sm text-ink2">
            <li>1. {tr('In the parent’s bank app (Family guardian above), get a 6-digit code with their PIN.', '在长辈的银行 App 里（上面的“亲情守护”）用交易密码获取 6 位守护码。')}</li>
            <li>2. {tr('Type it here within 10 minutes. It works once.', '10 分钟内在这里输入。只能用一次。')}</li>
          </ol>
          <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label={tr('What do you call them?', '你怎么称呼TA？')}>
            {WARD_LABELS.map(([z, en]) => (
              <button key={z} type="button" role="radio" aria-checked={wardLabel === z} onClick={() => setWardLabel(z)}
                className={`btn shrink-0 px-3 py-1 text-sm ${wardLabel === z ? 'btn-ink' : 'btn-line'}`}>{tr(en, z)}</button>
            ))}
          </div>
          <input className="field num text-center text-2xl tracking-[0.4em]" inputMode="numeric" maxLength={6} value={code}
            onChange={(e) => { setCode(e.target.value.replace(/\D/g, '')); setMessage('') }}
            placeholder={tr('6-digit code', '6 位守护码')} aria-label={tr('Family guardian code', '守护码')} />
          {offered && code === offered && <p className="text-xs text-[var(--action)]">{tr('The code from the bank app above is filled in.', '已填入上面银行 App 里的守护码。')}</p>}
          <button className="btn btn-ink w-full" disabled={busy || code.length !== 6}>{busy ? tr('Linking…', '绑定中…') : tr('Start watching over', '开始守护')}</button>
          {message && <p role="alert" className="text-sm text-cinnabar">{message}</p>}
          <p className="text-xs text-ink2">{tr('A guardian only gets alerts and can only protect. They never see balances and can never move money.', '守护人只收提醒、只能保护：看不到余额，也不能动钱。')}</p>
        </form>
      ) : (
        <div className="space-y-3 bg-paper2 p-4">
          <div className="card space-y-3 p-4">
            <div className="flex items-center gap-3">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[var(--action-wash,var(--paper2))] text-lg font-semibold text-[var(--action)]">{(linked.ward_label || '家')[0]}</span>
              <div className="min-w-0 flex-1">
                <p className="font-semibold">{linked.ward_label} · {state?.ward ?? linked.ward}</p>
                <p className="text-xs text-ink2">{tr(`You watch over them as their ${who}`, `你是TA的${who}`)}</p>
              </div>
              <span className={`flex items-center gap-1 text-xs ${feed.isError ? 'text-ink2' : 'text-[var(--action)]'}`}>
                <span className={`h-2 w-2 rounded-full ${feed.isError ? 'bg-[var(--ink3,#a3a9b2)]' : 'bg-[var(--action)]'}`} aria-hidden />
                {feed.isError ? tr('Reconnecting…', '连接中…') : tr('Live', '实时守护中')}
              </span>
            </div>
            {state && <div className="flex flex-wrap gap-1.5 text-xs">
              <Badge tone={state.cards_frozen ? 'amber' : 'green'}>{state.cards_frozen ? tr('Cards frozen', '卡已冻结') : tr('Cards working', '卡片正常')}</Badge>
              <Badge tone={state.paused ? 'amber' : 'green'}>{state.paused ? tr('Payments paused', '付款已暂停') : tr('Payments on', '付款正常')}</Badge>
            </div>}
            <div className="grid gap-2">
              <button type="button" className="btn btn-cinnabar" disabled={busy || !state?.cards_active} onClick={() => void act('freeze')}>{tr('Freeze cards', '一键冻结卡')}</button>
              <button type="button" className="btn btn-line" disabled={busy || !state || state.paused} onClick={() => void act('pause')}>{tr('Pause payments', '暂停小狐付款')}</button>
            </div>
            {toast && <p role="status" className="text-sm font-semibold text-[var(--action)]">{toast}</p>}
          </div>

          <p className="text-sm font-semibold">{tr('Alerts', '提醒')}</p>
          <div className="max-h-[420px] space-y-2 overflow-y-auto" aria-live="polite">
            {!items.length && <p className="card p-4 text-sm text-ink2">{tr('Nothing suspicious yet. Try sending a scam text from the parent’s chat, e.g. “Someone says my health card is frozen and sent a link”.',
              '暂时没有可疑情况。可以在长辈的聊天里发一条诈骗短信试试，比如“有人说我医保卡冻结了，让我点链接解冻”。')}</p>}
            {items.map((a) => (
              <article key={a.id} className={`card msg-in space-y-1.5 border-l-4 p-3.5 ${a.handled ? 'border-l-[var(--action)]' : RED.has(a.kind) ? 'border-l-[var(--cinnabar)]' : 'border-l-[var(--amber)]'} ${fresh.includes(a.id) ? 'ring-2 ring-[var(--cinnabar)]' : ''}`}>
                <p className="flex items-start gap-2 font-semibold"><span aria-hidden>{MARK[a.kind] ?? '⚠️'}</span><span className="flex-1">{a.title}</span></p>
                <p className="text-xs text-ink2">{when(a.at, zh)}</p>
                <p className="whitespace-pre-wrap text-sm">{a.body}</p>
                {a.handled
                  ? <p className="text-xs font-semibold text-[var(--action)]">✓ {tr('Handled', '已处理')}</p>
                  : <div className="flex flex-wrap gap-1.5 pt-1">
                    {a.actions.includes('cancel') && <button type="button" className="btn btn-cinnabar px-3 py-1 text-xs" disabled={busy} onClick={() => void act('cancel', a.id)}>{tr('Stop this transfer', '撤销这笔转账')}</button>}
                    <button type="button" className="btn btn-line px-3 py-1 text-xs" disabled={busy} onClick={() => void act('freeze', a.id)}>{tr('Freeze cards', '冻结卡')}</button>
                    <button type="button" className="btn btn-line px-3 py-1 text-xs" disabled={busy} onClick={() => void act('pause', a.id)}>{tr('Pause payments', '暂停付款')}</button>
                  </div>}
              </article>
            ))}
          </div>
          {message && <p role="alert" className="text-sm text-cinnabar">{message}</p>}
          <div className="flex items-center justify-between gap-2 text-xs text-ink2">
            <span>{tr('Never balances, never approvals, never money moved.', '看不到余额，不能确认，也不能动钱。')}</span>
            <button type="button" className="min-h-10 px-2 font-semibold text-cinnabar" onClick={() => void unlink()}>{tr('Stop', '结束守护')}</button>
          </div>
        </div>
      )}
    </section>
  )
}
