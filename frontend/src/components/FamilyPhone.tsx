import { useEffect, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, errorText, guardianCall, type GuardianAlert, type GuardianBills, type GuardianLinked, type GuardianState } from '../api/client'
import { useLang } from '../i18n'
import { yuan } from '../lib/format'
import { Badge } from './bits'
import { Icon } from './Icon'

/** This tab's storage, which may be missing: the panel works without it (the link lasts until the tab closes). */
function stored(key: string): GuardianLinked | null {
  try { return JSON.parse(sessionStorage.getItem(key) ?? 'null') } catch { return null }
}
function keep(key: string, value: GuardianLinked | null) {
  try { if (value) sessionStorage.setItem(key, JSON.stringify(value)); else sessionStorage.removeItem(key) } catch { /* storage unavailable */ }
  window.dispatchEvent(new Event('ba-guardian'))  // the other views of the family phone in this tab follow
}
const guardianKey = (userId?: string) => `ba_guardian_${userId}`
/** The simulated son's phone link for this customer, kept in this tab (the stage set-up stores it here). */
export function keepGuardian(userId: string | undefined, value: GuardianLinked | null) { keep(guardianKey(userId), value) }
function useLinked(userId?: string) {
  const key = guardianKey(userId)
  const [linked, setLinked] = useState<GuardianLinked | null>(() => stored(key))
  useEffect(() => {
    const follow = () => setLinked(stored(key))
    follow()
    window.addEventListener('ba-guardian', follow)
    return () => window.removeEventListener('ba-guardian', follow)
  }, [key])
  return linked
}

const WARD_LABELS: [string, string][] = [['妈妈', 'Mom'], ['爸爸', 'Dad'], ['奶奶', 'Grandma'], ['爷爷', 'Grandpa'], ['家人', 'Family']]
const FAMILY_EN: Record<string, string> = { 儿子: 'son', 女儿: 'daughter', 配偶: 'partner', 老伴: 'partner', 孙子: 'grandson', 孙女: 'granddaughter', 家人: 'family' }
const MARK: Record<string, string> = { scam: '⚠️', photo_scam: '📷', risky_payment: '💸', delayed_transfer: '⏳', lock: '🔒', confirm_request: '🤝', consent: 'ℹ️', daily_activity: '📊', payment_note: '✓' }
const RED = new Set(['scam', 'photo_scam', 'delayed_transfer', 'confirm_request', 'daily_activity'])
const QUIET = new Set(['consent', 'payment_note'])  // for information: nothing to buzz about

/** The parent's bills, read-only, for a guardian they allowed in their own bank app. Never a balance. */
function Bills({ token }: { token: string }) {
  const { tr, lang } = useLang()
  const [offset, setOffset] = useState(0)
  const bills = useQuery({ queryKey: ['guardian-bills', token, offset, lang], queryFn: () => guardianCall<GuardianBills>(token, 'GET', `/bills?offset=${offset}`, lang), retry: false })
  const b = bills.data
  return (
    <div className="card space-y-2 p-4" data-testid="guardian-bills">
      <div className="flex items-center justify-between gap-2">
        <p className="font-semibold">{tr('Their bills', 'TA的账单')}{b ? ` · ${b.month}` : ''}</p>
        <div className="flex gap-1">
          <button type="button" className="btn btn-line px-2 py-0.5 text-xs" disabled={offset <= -11} onClick={() => setOffset(offset - 1)}>{tr('Earlier', '上个月')}</button>
          <button type="button" className="btn btn-line px-2 py-0.5 text-xs" disabled={offset >= 0} onClick={() => setOffset(offset + 1)}>{tr('Later', '下个月')}</button>
        </div>
      </div>
      {bills.isError && <p className="text-sm text-cinnabar">{errorText(bills.error, lang)}</p>}
      {b && <>
        <p className="text-sm">{tr('Spent', '支出')} <span className="num font-semibold">{yuan(b.spend_fen)}</span> · {tr('Income', '收入')} <span className="num">{yuan(b.income_fen)}</span></p>
        <ul className="space-y-0.5 text-xs text-ink2">{b.categories.slice(0, 5).map((c) => <li key={c.category} className="flex justify-between"><span>{c.category}</span><span className="num">{yuan(c.fen)}</span></li>)}</ul>
        <ul className="max-h-48 divide-y divide-[var(--rule)] overflow-y-auto text-sm">
          {b.items.slice(0, 20).map((t, i) => (
            <li key={i} className="flex justify-between gap-2 py-1"><span className="min-w-0 truncate">{t.at.slice(5)} · {t.who}</span><span className={`num shrink-0 ${t.fen > 0 ? 'text-[var(--jade)]' : ''}`}>{t.fen > 0 ? '+' : ''}{yuan(t.fen)}</span></li>
          ))}
        </ul>
        <p className="text-xs text-ink2">{tr('Read-only. They can stop sharing in their bank app at any time.', '只读。TA随时可以在银行 App 里关闭。')}</p>
      </>}
    </div>
  )
}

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
  const qc = useQueryClient()
  const { tr, lang } = useLang()
  const zh = lang === 'zh'
  const key = guardianKey(userId)
  const fromStore = useLinked(userId)
  const [linked, setLinked] = useState<GuardianLinked | null>(fromStore)
  useEffect(() => { setLinked(fromStore) }, [fromStore])
  const [code, setCode] = useState('')
  const [wardLabel, setWardLabel] = useState('妈妈')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [toast, setToast] = useState('')
  const [showBills, setShowBills] = useState(false)  // folded, so the phone stays short beside the page

  useEffect(() => { if (offered) { setCode(offered); setMessage('') } }, [offered])

  const feed = useQuery({
    queryKey: ['guardian-alerts', linked?.token, lang],
    queryFn: () => guardianCall<{ state: GuardianState; items: GuardianAlert[] }>(linked!.token, 'GET', '/alerts', lang),
    enabled: !!linked, refetchInterval: 3000, retry: false,
  })
  // the parent ended it in their bank app: this phone forgets the link
  useEffect(() => {
    if (feed.error instanceof ApiError && feed.error.code === 'NOT_GUARDIAN') {
      keep(key, null); setLinked(null); setShowBills(false)
      void qc.invalidateQueries({ queryKey: ['guardians'] })
    }
  }, [feed.error, key, qc])
  async function link(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setMessage('')
    try {
      const out = await guardianCall<GuardianLinked>('', 'POST', '/link', lang, { code, ward_label: wardLabel })
      keep(key, out); setLinked(out); setCode(''); setShowBills(false)
      void qc.invalidateQueries({ queryKey: ['guardians'] })
    } catch (err) {
      setMessage(errorText(err, lang)); setCode('')
    } finally {
      setBusy(false)
    }
  }

  async function act(action: 'freeze' | 'pause' | 'cancel' | 'approve' | 'reject', alertId?: string) {
    if (!linked) return
    const ask = {
      approve: tr('Let this payment go ahead? Only say yes if you have checked with them that it is really theirs.', '同意这笔转账吗？最好先和TA确认过，确实是TA自己要转的。'),
      reject: tr('Decline this payment? It is cancelled and no money leaves their account.', '拒绝这笔转账吗？会取消，钱不会转出。'),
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
    setBusy(true); setMessage('')
    try {
      try { await guardianCall(linked.token, 'POST', '/unlink', lang, {}) }
      catch (err) { if (!(err instanceof ApiError && err.code === 'NOT_GUARDIAN')) throw err }
      keep(key, null); setLinked(null); setShowBills(false); setToast('')
      await qc.invalidateQueries({ queryKey: ['guardians'] })
    } catch (err) { setMessage(errorText(err, lang)) }
    finally { setBusy(false) }
  }

  const state = feed.data?.state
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
          <p className="text-xs text-ink2">{tr('On their own a guardian gets alerts and can only protect; they never see balances. Seeing the bills or confirming large payments needs the parent to switch it on in their bank app.', '守护人自己只能收提醒、做保护，看不到余额。查看账单、确认大额转账，要长辈本人在银行 App 里开启。')}</p>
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
              {state.sees_bills && <Badge tone="green">{tr('Bills shared', '可看账单')}</Badge>}
              {state.confirms_large && <Badge tone="green">{tr('You confirm large payments', '大额转账由你确认')}</Badge>}
            </div>}
            <div className="grid gap-2">
              <button type="button" className="btn btn-cinnabar" disabled={busy || !state?.cards_active} onClick={() => void act('freeze')}>{tr('Freeze cards', '一键冻结卡')}</button>
              <button type="button" className="btn btn-line" disabled={busy || !state || state.paused} onClick={() => void act('pause')}>{tr('Pause payments', '暂停小狐付款')}</button>
            </div>
            {toast && <p role="status" className="text-sm font-semibold text-[var(--action)]">{toast}</p>}
          </div>

          {state?.sees_bills && (showBills
            ? <><Bills token={linked.token} /><button type="button" className="btn btn-line w-full py-1.5 text-sm" onClick={() => setShowBills(false)}>{tr('Hide their bills', '收起账单')}</button></>
            : <button type="button" className="btn btn-line w-full py-1.5 text-sm" onClick={() => setShowBills(true)}>{tr('See their bills', '查看TA的账单')}</button>)}

          <p className="text-xs text-ink2">{tr('Logs about your parent appear in the main chat.', '关于家人的日志会出现在主聊天里。')}</p>
          {message && <p role="alert" className="text-sm text-cinnabar">{message}</p>}
          <div className="flex items-center justify-between gap-2 text-xs text-ink2">
            <span>{tr('Never balances; never starts or changes a payment.', '看不到余额，也不能发起或修改付款。')}</span>
            <button type="button" className="min-h-10 px-2 font-semibold text-cinnabar" disabled={busy} onClick={() => void unlink()}>{tr('Stop', '结束守护')}</button>
          </div>
        </div>
      )}
    </section>
  )
}

/** The family phone's logs for this customer (only in a tab where the simulated son's phone is linked), for the main
 * chat: the alerts the son's Mini Program shows, less the notes on permissions and the "about to pay" line for a payment
 * that also has its 同意 / 拒绝 card. */
export function useGuardianLogs(userId?: string) {
  const { lang } = useLang()
  const linked = useLinked(userId)
  const feed = useQuery({
    queryKey: ['guardian-alerts', linked?.token, lang],
    queryFn: () => guardianCall<{ state: GuardianState; items: GuardianAlert[] }>(linked!.token, 'GET', '/alerts', lang),
    enabled: !!linked, refetchInterval: 3000, retry: false,
  })
  const all = feed.data?.items ?? []
  const asked = new Set(all.filter((a) => a.kind === 'confirm_request').map((a) => a.plan_id))
  const items = all.filter((a) => a.kind !== 'consent' && !(a.kind === 'risky_payment' && asked.has(a.plan_id)))
  return { token: linked?.token ?? null, who: linked?.label ?? '家人', state: feed.data?.state, items, refetch: feed.refetch }
}

/** One log in the main chat, as a message from the son's phone (亲情守护): what happened, and the son's own buttons. */
export function GuardianLogMessage({ a, token, who, state, onDone }: { a: GuardianAlert; token: string; who: string; state?: GuardianState; onDone?: () => void }) {
  const { tr, lang } = useLang()
  const zh = lang === 'zh'
  const [busy, setBusy] = useState(false)
  const [toast, setToast] = useState('')
  const [bills, setBills] = useState(false)
  const quiet = QUIET.has(a.kind)

  async function act(action: string) {
    setBusy(true)
    try {
      const out = await guardianCall<{ text: string }>(token, 'POST', '/act', lang, { action, alert_id: a.id })
      setToast(out.text)
      onDone?.()
    } catch (err) {
      setToast(errorText(err, lang))
    } finally {
      setBusy(false)
    }
  }

  const tone = a.handled || quiet || a.request?.outcome ? 'border-l-[var(--action)]' : RED.has(a.kind) ? 'border-l-[var(--cinnabar)]' : 'border-l-[var(--amber)]'
  const name = zh ? who : FAMILY_EN[who] ?? 'family'
  return (
    <div className="msg-in flex gap-2.5" data-testid="guardian-log" title={a.at}>
      <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--action)] text-[var(--action-ink)]" aria-hidden><Icon name="users" size={14} /></span>
      <div className="min-w-0 flex-1 space-y-1">
        <p className="text-xs font-semibold text-ink2">{tr(`Family guardian · your ${name}'s phone`, `亲情守护 · ${name}的手机`)} · {when(a.at, zh)}</p>
        <article className={`card w-full max-w-xl space-y-1.5 border-l-4 p-3.5 ${tone}`}>
          <p className="flex items-start gap-2 font-semibold leading-snug"><span aria-hidden>{MARK[a.kind] ?? '⚠️'}</span><span className="flex-1">{a.title}</span></p>
          <p className="whitespace-pre-wrap text-sm text-ink2">{a.body}</p>
          {a.request && a.request.status === 'pending' && a.actions.includes('approve') && (
            <p className="text-xs font-semibold text-cinnabar">{tr(`Answer by ${a.request.until}, or it is cancelled`, `请在 ${a.request.until} 前回复，否则自动取消`)}</p>
          )}
          {a.request?.outcome
            ? <p className="text-sm font-semibold text-[var(--action)]">{a.request.outcome}</p>
            : a.handled && !quiet
              ? <p className="text-xs font-semibold text-[var(--action)]">✓ {tr('Handled', '已处理')}</p>
              : (a.actions.length > 0 || a.kind === 'daily_activity') && <div className="flex flex-wrap gap-1.5 pt-1">
                {a.actions.includes('approve') && <button type="button" className="btn btn-ink px-6 py-1.5 text-sm" disabled={busy} onClick={() => void act('approve')}>{tr('Approve', '同意')}</button>}
                {a.actions.includes('reject') && <button type="button" className="btn btn-cinnabar px-6 py-1.5 text-sm" disabled={busy} onClick={() => void act('reject')}>{tr('Decline', '拒绝')}</button>}
                {a.actions.includes('cancel') && <button type="button" className="btn btn-cinnabar px-3 py-1 text-xs" disabled={busy} onClick={() => void act('cancel')}>{tr('Stop this transfer', '撤销这笔转账')}</button>}
                {a.actions.includes('freeze') && !a.actions.includes('approve') && <button type="button" className="btn btn-line px-3 py-1 text-xs" disabled={busy} onClick={() => void act('freeze')}>{tr('Freeze cards', '冻结卡')}</button>}
                {a.actions.includes('pause') && !a.actions.includes('approve') && <button type="button" className="btn btn-line px-3 py-1 text-xs" disabled={busy} onClick={() => void act('pause')}>{tr('Pause payments', '暂停付款')}</button>}
                {a.kind === 'daily_activity' && state?.sees_bills && <button type="button" className="btn btn-line px-3 py-1 text-xs" onClick={() => setBills(!bills)}>{bills ? tr('Hide bills', '收起账单') : tr('See their bills', '查看账单')}</button>}
              </div>}
          {bills && <Bills token={token} />}
          {toast && <p role="status" className="text-sm font-semibold text-[var(--action)]">{toast}</p>}
        </article>
      </div>
    </div>
  )
}

/** 亲情守护 on stage: the son's 同意 / 拒绝 for a payment waiting on him, drawn inside the payment's own card in the main
 * chat, so the chat shows one card, not the card and his phone's log of it. Only in a tab where his phone is linked
 * (the same condition as the logs); the answer is his, through his phone's own token, exactly as in his Mini Program. */
export function GuardianAnswer({ userId, planId, onDone }: { userId?: string; planId: string; onDone?: () => void }) {
  const { tr, lang } = useLang()
  const family = useGuardianLogs(userId)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const ask = family.items.find((a) => a.kind === 'confirm_request' && a.plan_id === planId)
  if (!family.token || !ask || ask.handled || ask.request?.status !== 'pending' || !ask.actions.includes('approve')) return null
  const name = lang === 'zh' ? family.who : FAMILY_EN[family.who] ?? 'family'
  async function act(action: 'approve' | 'reject') {
    setBusy(true); setError('')
    try {
      await guardianCall<{ text: string }>(family.token!, 'POST', '/act', lang, { action, alert_id: ask!.id })
      void family.refetch()
      onDone?.()
    } catch (err) {
      setError(errorText(err, lang))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="mt-3" data-testid="guardian-answer">
      <p className="text-xs font-semibold text-ink2">{tr(`Your ${name}'s phone answers:`, `${name}的手机回复：`)}</p>
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        <button type="button" className="btn btn-ink px-6 py-1.5 text-sm" disabled={busy} onClick={() => void act('approve')}>{tr('Approve', '同意')}</button>
        <button type="button" className="btn btn-cinnabar px-6 py-1.5 text-sm" disabled={busy} onClick={() => void act('reject')}>{tr('Decline', '拒绝')}</button>
      </div>
      {error && <p className="mt-1.5 text-xs text-cinnabar" role="alert">{error}</p>}
    </div>
  )
}
