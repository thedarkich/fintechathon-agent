import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorText } from '../api/client'
import { useLang } from '../i18n'
import { Badge, Notice, PageHead, Section } from '../components/bits'
import { Icon } from '../components/Icon'
import { useAuth } from '../lib/auth'
import { FamilyPhone, keepGuardian } from '../components/FamilyPhone'
import { useChat } from '../lib/chat'

/** This tab's storage, which may be missing (private windows, blocked site data): the page works without it. The chat's
 * credential lives here too, never in localStorage (security best practice, as for the operator token): it is gone
 * when the tab closes, and linking again takes the PIN. */
function stored<T>(key: string, fallback: T): T {
  try { return JSON.parse(sessionStorage.getItem(key) ?? 'null') ?? fallback } catch { return fallback }
}
function keep(key: string, value: unknown) {
  try { sessionStorage.setItem(key, JSON.stringify(value)) } catch { /* storage unavailable */ }
}
function drop(key: string) {
  try { localStorage.removeItem(key); sessionStorage.removeItem(key) } catch { /* storage unavailable */ }
}

/**
 * The real WeCom assistant, shown only when the bank's bot is switched on: the app hands out a one-time code for the
 * PIN, the customer sends it to the bot in WeCom, and from then on that WeCom account can ask and plan (the yes is
 * still given here, in the app).
 */
function WecomSection() {
  const { tr, lang } = useLang()
  const { user } = useAuth()
  const qc = useQueryClient()
  const [code, setCode] = useState<{ code: string; expires_at: number } | null>(null)
  const [pin, setPin] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  // while a code is out, look every few seconds whether it has been used in WeCom
  const link = useQuery({ queryKey: ['wecom-link'], queryFn: api.wecomLink, refetchInterval: code ? 3000 : false })
  const data = link.data
  useEffect(() => { if (data?.linked) setCode(null) }, [data?.linked])
  if (!data || data.bot === 'off') return null

  async function getCode(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setMessage('')
    try {
      setCode(await api.wecomCode(pin)); setPin('')
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setBusy(false)
    }
  }

  async function unlink() {
    setBusy(true); setMessage('')
    try {
      await api.unlinkWecom()
      void qc.invalidateQueries({ queryKey: ['wecom-link'] })
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setBusy(false)
    }
  }

  const state = data.bot === 'online' ? <Badge tone="green">{tr('Bot online', '机器人在线')}</Badge>
    : data.bot === 'auth_failed' ? <Badge tone="red">{tr('Bot ID or Secret refused', 'Bot ID 或 Secret 不对')}</Badge>
      : <Badge tone="grey">{tr('Bot connecting', '机器人连接中')}</Badge>
  const until = code ? new Date(code.expires_at * 1000).toLocaleTimeString(lang === 'zh' ? 'zh-CN' : 'en-GB', { hour: '2-digit', minute: '2-digit' }) : ''

  return (
    <Section title={tr('WeCom assistant (real)', '企业微信助手（真实）')} aside={state}>
      <div className="card space-y-3 p-5 max-sm:p-4">
        {data.linked ? <>
          <p className="text-sm">{tr(`Linked to WeCom account ${data.userid}, ${data.linked_at?.slice(0, 10)}. Message Foxy there: questions are answered in the chat, and anything that needs your OK comes with a link back to this app.`,
            `已绑定企业微信账号 ${data.userid}（${data.linked_at?.slice(0, 10)}）。在企业微信里直接给小狐发消息：查询在聊天里回答，需要确认的操作会给你一个链接回到 App。`)}</p>
          <button type="button" className="btn btn-line text-cinnabar" disabled={busy} onClick={() => void unlink()}>{tr('Unlink', '解除绑定')}</button>
        </> : code ? <>
          <p className="text-sm">{tr('In WeCom, open “中联银行小狐” and send:', '在企业微信里打开「中联银行小狐」，发送：')}</p>
          <p className="num rounded-box bg-paper2 px-4 py-3 text-center text-2xl font-semibold tracking-[0.2em]">{tr('bind', '绑定')} {code.code}</p>
          <p className="text-xs text-ink2">{tr(`Works once, until ${until}. This page updates when it's used.`, `只能用一次，${until} 前有效。用过之后这里会自动更新。`)}</p>
          <button type="button" className="btn btn-line" onClick={() => setCode(null)}>{tr('Cancel', '取消')}</button>
        </> : <form onSubmit={getCode} className="grid gap-2">
          <p className="text-sm text-ink2">{tr('Talk to Foxy in WeCom for real. Get a one-time code here, which takes your transaction PIN, then send it to the bot.',
            '在企业微信里和小狐真实对话。先在这里获取一次性绑定码（需要交易密码），再发给企业微信里的机器人。')}</p>
          <input className="field num tracking-[0.4em]" type="password" inputMode="numeric" maxLength={6} value={pin}
            onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} placeholder={tr('Transaction PIN', '交易密码')} aria-label={tr('Transaction PIN for WeCom', '企业微信绑定用的交易密码')} />
          {user?.demo_pin && (
            <p className="flex items-center justify-between gap-2 text-xs text-ink2">
              {tr(`Demo account: the PIN is ${user.demo_pin}`, `演示账户：交易密码是 ${user.demo_pin}`)}
              <button type="button" className="min-h-10 px-2 font-semibold text-[var(--action)]" onClick={() => setPin(user.demo_pin ?? '')}>{tr('Fill it in', '填入')}</button>
            </p>
          )}
          <button className="btn btn-ink" disabled={busy || pin.length !== 6}>{busy ? tr('Getting a code…', '获取中…') : tr('Get a link code', '获取绑定码')}</button>
        </form>}
        {message && <p role="alert" className="text-sm text-cinnabar">{message}</p>}
      </div>
    </Section>
  )
}

/**
 * The real WeChat Mini Program (miniprogram/ in the repository): the app hands out a one-time code for the PIN, the
 * customer types it into the Mini Program, and from then on it can ask and plan; the yes is still given here.
 */
function MiniProgramSection() {
  const { tr, lang } = useLang()
  const { user } = useAuth()
  const qc = useQueryClient()
  const [code, setCode] = useState<{ code: string; expires_at: number } | null>(null)
  const [pin, setPin] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  // while a code is out, look every few seconds whether the Mini Program has used it
  const link = useQuery({ queryKey: ['mini-link'], queryFn: api.miniLink, refetchInterval: code ? 3000 : false })
  const data = link.data
  useEffect(() => { if (data?.linked) setCode(null) }, [data?.linked])
  if (!data) return null

  async function getCode(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setMessage('')
    try {
      setCode(await api.miniCode(pin)); setPin('')
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setBusy(false)
    }
  }

  async function unlink() {
    setBusy(true); setMessage('')
    try {
      await api.unlinkMini()
      void qc.invalidateQueries({ queryKey: ['mini-link'] })
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setBusy(false)
    }
  }

  const until = code ? new Date(code.expires_at * 1000).toLocaleTimeString(lang === 'zh' ? 'zh-CN' : 'en-GB', { hour: '2-digit', minute: '2-digit' }) : ''
  const state = data.linked ? <Badge tone="green">{tr('Linked', '已绑定')}</Badge> : <Badge tone="grey">{tr('Not linked', '未绑定')}</Badge>
  return (
    <Section title={tr('WeChat Mini Program (real)', '微信小程序（真实）')} aside={state}>
      <div className="card space-y-3 p-5 max-sm:p-4" data-testid="mini-program">
        {data.linked ? <>
          <p className="text-sm">{tr(`Linked, ${data.linked_at?.slice(0, 10)}${data.verified_by_wechat ? `, WeChat account ${data.openid}` : ' (test mode: without the AppSecret WeChat did not check the account)'}. Ask Foxy in the Mini Program: anything that needs your OK comes with a link back to this app.`,
            `已绑定（${data.linked_at?.slice(0, 10)}${data.verified_by_wechat ? `，微信账号 ${data.openid}` : '，测试模式：未配置 AppSecret，微信没有核实账号'}）。在小程序里问小狐：需要确认的操作会给你一个链接回到 App。`)}</p>
          <button type="button" className="btn btn-line text-cinnabar" disabled={busy} onClick={() => void unlink()}>{tr('Unlink', '解除绑定')}</button>
        </> : code ? <>
          <p className="text-sm">{tr('In the Mini Program “中联银行小狐”, enter this link code:', '在「中联银行小狐」小程序里输入这个绑定码：')}</p>
          <p className="num rounded-box bg-paper2 px-4 py-3 text-center text-3xl font-semibold tracking-[0.3em]">{code.code}</p>
          <p className="text-xs text-ink2">{tr(`Works once, until ${until}. This page updates when it's used.`, `只能用一次，${until} 前有效。用过之后这里会自动更新。`)}</p>
          <button type="button" className="btn btn-line" onClick={() => setCode(null)}>{tr('Cancel', '取消')}</button>
        </> : <form onSubmit={getCode} className="grid gap-2">
          <p className="text-sm text-ink2">{tr('Talk to Foxy in WeChat. Get a one-time code here, which takes your transaction PIN, then enter it in the Mini Program.',
            '在微信小程序里和小狐对话。先在这里获取一次性绑定码（需要交易密码），再在小程序里输入。')}</p>
          <input className="field num tracking-[0.4em]" type="password" inputMode="numeric" maxLength={6} value={pin}
            onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} placeholder={tr('Transaction PIN', '交易密码')} aria-label={tr('Transaction PIN for the Mini Program', '小程序绑定用的交易密码')} />
          {user?.demo_pin && (
            <p className="flex items-center justify-between gap-2 text-xs text-ink2">
              {tr(`Demo account: the PIN is ${user.demo_pin}`, `演示账户：交易密码是 ${user.demo_pin}`)}
              <button type="button" className="min-h-10 px-2 font-semibold text-[var(--action)]" onClick={() => setPin(user.demo_pin ?? '')}>{tr('Fill it in', '填入')}</button>
            </p>
          )}
          <button className="btn btn-ink" disabled={busy || pin.length !== 6}>{busy ? tr('Getting a code…', '获取中…') : tr('Get a link code', '获取绑定码')}</button>
        </form>}
        {message && <p role="alert" className="text-sm text-cinnabar">{message}</p>}
      </div>
    </Section>
  )
}

const GUARDIAN_LABELS: [string, string][] = [['儿子', 'Son'], ['女儿', 'Daughter'], ['配偶', 'Partner'], ['孙子', 'Grandson'], ['孙女', 'Granddaughter'], ['家人', 'Family']]

/**
 * 亲情守护: a family member, on their own WeChat, is told at once about scam scripts, risky payments and safety locks,
 * and can freeze the cards, pause Foxy or stop a delayed transfer. Never balances, never a payment started or changed.
 * The customer invites them here with the PIN (a one-time code) and can end it any time. Two more permissions are the
 * customer's to give, one family member at a time and each with the PIN: seeing the bills, and confirming large
 * payments (a payment that needs the PIN and a code then also waits for that family member's yes). Either is switched
 * off here at any time; the family member can't switch either on.
 */
function GuardianSection({ onTry }: { onTry: (code: string) => void }) {
  const { tr, lang } = useLang()
  const { user } = useAuth()
  const qc = useQueryClient()
  const [code, setCode] = useState<{ code: string; expires_at: number } | null>(null)
  const [pin, setPin] = useState('')
  const [label, setLabel] = useState('儿子')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  // a permission being switched: which family member, which one, on or off, and the PIN it takes
  const [editing, setEditing] = useState<{ id: string; what: 'bills' | 'confirm'; on: boolean } | null>(null)
  const [consentPin, setConsentPin] = useState('')
  const list = useQuery({ queryKey: ['guardians'], queryFn: api.guardians, refetchInterval: code ? 3000 : false })
  const items = list.data?.items ?? []
  const count = useRef(items.length)
  useEffect(() => { if (items.length > count.current) setCode(null); count.current = items.length }, [items.length])

  async function invite(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setMessage('')
    try {
      setCode(await api.guardianCode(pin, label)); setPin('')
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setBusy(false)
    }
  }

  async function change(id: string, what: 'bills' | 'confirm', on: boolean, pinGiven?: string) {
    // hiding the bills again needs nothing; everything else takes the PIN
    if (!pinGiven && (on || what === 'confirm')) { setEditing({ id, what, on }); setConsentPin(''); setMessage(''); return }
    setBusy(true); setMessage('')
    try {
      await api.guardianConsent(id, what, on, pinGiven)
      setEditing(null); setConsentPin('')
      void qc.invalidateQueries({ queryKey: ['guardians'] })
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setBusy(false)
    }
  }

  async function remove(id: string) {
    setBusy(true); setMessage('')
    try {
      await api.removeGuardian(id)
      void qc.invalidateQueries({ queryKey: ['guardians'] })
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setBusy(false)
    }
  }

  const until = code ? new Date(code.expires_at * 1000).toLocaleTimeString(lang === 'zh' ? 'zh-CN' : 'en-GB', { hour: '2-digit', minute: '2-digit' }) : ''
  const named = (zh: string) => tr(GUARDIAN_LABELS.find(([z]) => z === zh)?.[1] ?? 'Family', zh)
  return (
    <Section title={tr('Family guardian settings', '亲情守护设置')} aside={items.length ? <Badge tone="green">{tr(`${items.length} watching`, `${items.length} 位家人`)}</Badge> : <Badge tone="grey">{tr('Off', '未开启')}</Badge>}>
      <div className="card space-y-4 p-5 max-sm:p-4" data-testid="guardians">
        <p className="text-sm text-ink2">{tr('Your family is told at once about scams, risky payments and locks, and can freeze your cards, pause payments or stop a delayed transfer. They never see your balance and can never start or change a payment. Two more permissions are yours to give, with your PIN, and to take back here at any time.',
          '家人第一时间知道诈骗话术、有风险的付款和安全锁，可以帮你冻结卡、暂停付款、撤销还没到账的转账；看不到余额，也不能替你发起或修改付款。另外两项权限由你用交易密码开启，随时可以在这里关闭。')}</p>
        {items.map((g) => (
          <div key={g.id} className="rounded-tile border border-[var(--rule)] p-4" data-testid={`guardian-${g.label}`}>
            <div className="flex items-center gap-3">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[var(--action-wash,var(--paper2))] font-semibold text-[var(--action)]" aria-hidden>{g.label[0]}</span>
              <span className="min-w-0 flex-1"><span className="block font-semibold">{named(g.label)}</span>
                <span className="block text-xs text-ink2">{tr(`Watching over you since ${g.linked_at.slice(0, 10)}`, `${g.linked_at.slice(0, 10)} 起守护你`)}</span></span>
              <button type="button" className="min-h-10 px-2 text-sm font-semibold text-cinnabar" disabled={busy} onClick={() => void remove(g.id)}>{tr('End', '结束守护')}</button>
            </div>
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              {([['bills', g.sees_bills, 'chart', tr('Can see my bills', '可以查看我的账单'), tr('Read-only spending and transactions; never your balance', '只读：消费和交易明细，看不到余额')],
                ['confirm', g.confirms_large, 'lock', tr('Confirms my large payments', '大额转账要TA确认'), tr(`A payment that needs your PIN also waits for their yes (${list.data?.confirm_minutes ?? 30} min)`, `要交易密码的付款，还要等TA同意（${list.data?.confirm_minutes ?? 30} 分钟内）`)]] as const).map(([what, on, icon, name, hint]) => (
                <div key={what} className={`flex flex-col gap-2 rounded-box p-3 ${on ? 'bg-[var(--action-wash,var(--paper2))] shadow-[inset_0_0_0_1px_var(--action)]' : 'bg-paper2'}`}>
                  <span className="flex items-center gap-2 text-sm font-semibold"><Icon name={icon} size={15} className="text-[var(--action)]" />{name}</span>
                  <span className="flex-1 text-xs text-ink2">{hint}</span>
                  <button type="button" role="switch" aria-checked={on} disabled={busy} data-testid={`consent-${what}`}
                    aria-label={`${named(g.label)} · ${name}`} onClick={() => void change(g.id, what, !on)}
                    className={`btn self-start px-3 py-1 text-xs ${on ? 'btn-ink' : 'btn-line'}`}>{on ? tr('On · turn off', '已开启 · 关闭') : tr('Off · turn on', '未开启 · 开启')}</button>
                </div>
              ))}
            </div>
            {editing?.id === g.id && (
              <form className="mt-3 grid gap-2 rounded-box bg-paper2 p-3" onSubmit={(e) => { e.preventDefault(); void change(g.id, editing.what, editing.on, consentPin) }}>
                <p className="text-xs font-semibold">{editing.on
                  ? (editing.what === 'bills' ? tr(`Let your ${named(g.label).toLowerCase()} see your bills? Enter your PIN.`, `允许${g.label}查看你的账单？请输入交易密码。`)
                    : tr(`Ask your ${named(g.label).toLowerCase()} to confirm your large payments? Enter your PIN.`, `请${g.label}确认你的大额转账？请输入交易密码。`))
                  : tr(`Stop asking your ${named(g.label).toLowerCase()} to confirm large payments? They will be told. Enter your PIN.`, `不再需要${g.label}确认大额转账？TA会收到通知。请输入交易密码。`)}</p>
                <div className="flex gap-2">
                  <input className="field num min-w-0 flex-1 tracking-[0.4em]" type="password" inputMode="numeric" maxLength={6} value={consentPin} autoFocus
                    onChange={(e) => setConsentPin(e.target.value.replace(/\D/g, ''))} placeholder={tr('Transaction PIN', '交易密码')} aria-label={tr('Transaction PIN for this permission', '这项权限用的交易密码')} />
                  <button className="btn btn-ink" disabled={busy || consentPin.length !== 6}>{tr('Confirm', '确认')}</button>
                  <button type="button" className="btn btn-line" onClick={() => { setEditing(null); setConsentPin('') }}>{tr('Cancel', '取消')}</button>
                </div>
                {user?.demo_pin && (
                  <p className="flex items-center justify-between gap-2 text-xs text-ink2">
                    {tr(`Demo account: the PIN is ${user.demo_pin}`, `演示账户：交易密码是 ${user.demo_pin}`)}
                    <button type="button" className="min-h-10 px-2 font-semibold text-[var(--action)]" onClick={() => setConsentPin(user.demo_pin ?? '')}>{tr('Fill it in', '填入')}</button>
                  </p>
                )}
              </form>
            )}
          </div>
        ))}
        <div className="rounded-tile border border-dashed border-[var(--rule)] p-4">
          <p className="mb-2 text-sm font-semibold">{items.length ? tr('Invite someone else', '再邀请一位家人') : tr('Invite a family member', '邀请家人守护')}</p>
          {code ? <div className="grid gap-2">
            <p className="text-sm">{tr(`Ask your ${named(label).toLowerCase()} to open the “中联银行小狐” Mini Program on their own phone → Settings → Family guardian, and enter:`, `请${label}在自己手机上打开「中联银行小狐」小程序 → 设置 → 亲情守护，输入这个守护码：`)}</p>
            <p className="num rounded-box bg-paper2 px-4 py-3 text-center text-3xl font-semibold tracking-[0.3em]">{code.code}</p>
            <p className="text-xs text-ink2">{tr(`Works once, until ${until}. This page updates when it's used.`, `只能用一次，${until} 前有效。用过之后这里会自动更新。`)}</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn btn-ink flex-1" onClick={() => { onTry(code.code); document.getElementById('family-phone')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}>
                {tr('Try it here: use this code on the family phone', '在这里试试：把守护码填到“家人的手机”')}</button>
              <button type="button" className="btn btn-line" onClick={() => setCode(null)}>{tr('Cancel', '取消')}</button>
            </div>
          </div> : <form onSubmit={invite} className="grid gap-2">
            <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label={tr('Who', '是谁')}>
              {GUARDIAN_LABELS.map(([zh, en]) => (
                <button key={zh} type="button" role="radio" aria-checked={label === zh} onClick={() => setLabel(zh)}
                  className={`btn shrink-0 px-3 py-1 text-sm ${label === zh ? 'btn-ink' : 'btn-line'}`}>{tr(en, zh)}</button>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              <input className="field num min-w-[10rem] flex-1 tracking-[0.4em]" type="password" inputMode="numeric" maxLength={6} value={pin}
                onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} placeholder={tr('Transaction PIN', '交易密码')} aria-label={tr('Transaction PIN to invite a family guardian', '邀请家人守护用的交易密码')} />
              <button className="btn btn-ink" disabled={busy || pin.length !== 6}>{busy ? tr('Getting a code…', '获取中…') : tr('Get a guardian code', '获取守护码')}</button>
            </div>
            {user?.demo_pin && (
              <p className="flex items-center justify-between gap-2 text-xs text-ink2">
                {tr(`Demo account: the PIN is ${user.demo_pin}`, `演示账户：交易密码是 ${user.demo_pin}`)}
                <button type="button" className="min-h-10 px-2 font-semibold text-[var(--action)]" onClick={() => setPin(user.demo_pin ?? '')}>{tr('Fill it in', '填入')}</button>
              </p>
            )}
          </form>}
        </div>
        {message && <p role="alert" className="text-sm text-cinnabar">{message}</p>}
      </div>
    </Section>
  )
}

/**
 * 亲情守护 on stage: the parent's side of three scenarios, one tap each, on a demo account. The money moves (or
 * waits) through the assistant and the bank's own rules exactly as in real use; the son's side is the notification on
 * the assistant page (and the family phone below, and a real Mini Program linked to the same account).
 */
function FamilyDemoSection() {
  const { tr, lang } = useLang()
  const { user } = useAuth()
  const { conversationId, openConversation } = useChat()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [busy, setBusy] = useState<string | null>(null)
  const [done, setDone] = useState<string[]>([])
  const [message, setMessage] = useState('')
  const guardians = useQuery({ queryKey: ['guardians'], queryFn: api.guardians })
  const ready = (guardians.data?.items ?? []).some((g) => g.sees_bills && g.confirms_large)
  if (!user?.demo) return null

  async function run(key: string, task: () => Promise<string>) {
    setBusy(key); setMessage('')
    try {
      const said = await task()
      setDone((d) => [...d, said])
      void qc.invalidateQueries({ queryKey: ['guardians'] })
      void qc.invalidateQueries({ queryKey: ['plans'] })
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setBusy(null)
    }
  }

  const prepare = () => run('prepare', async () => {
    const linked = await api.demoGuardianPrepare(lang)
    keepGuardian(user.id, linked)
    void qc.invalidateQueries()  // a new day: balances, Home and the chat read again
    const day = linked.new_day ? linked.new_day.slice(5, 16).replace('T', ' ') : ''
    return tr('The son is linked and has both permissions: he can see the bills and confirms large payments.', '儿子已绑定，并开启了两项权限：可以查看账单、大额转账要他确认。')
      + (day ? tr(` The demo clock moved to ${day}, a new day without the earlier runs' payments.`, `演示时钟已到 ${day}，新的一天，之前演示的付款不算在今天。`) : '')
  })
  const scenario = (kind: 'small' | 'large' | 'many') => run(kind, async () => {
    const out = await api.demoGuardianScenario(kind, conversationId, lang)
    if (out.conversation_id) void openConversation(out.conversation_id)
    if (kind === 'many') return (out.text ?? '') + (out.told ? tr(" The son was told: over the day's line.", ' 已提醒儿子：今天超过了提醒线。') : '')
    if (kind === 'small') return tr("Mom sent ¥200 to Wang Fang: it went straight through. An everyday amount, so the son isn't bothered.", '妈妈给王芳转了 ¥200：直接到账。日常小额，不打扰儿子。')
    return out.status === 'awaiting_guardian'
      ? tr('Mom sent ¥5,000 to Wang Fang and verified it: it now waits for the son’s yes.', '妈妈给王芳转 ¥5,000，已输入密码和验证码：现在等儿子确认。')
      : tr(`Mom sent ¥5,000: ${out.status}. Set up the son first for it to wait.`, `妈妈转 ¥5,000：${out.status}。先点“准备演示”，才会等儿子确认。`)
  })

  const tiles: { key: 'small' | 'large' | 'many'; n: string; name: string; amount: string; what: string; outcome: string; tone: 'green' | 'amber' | 'red' }[] = [
    { key: 'small', n: '1', name: tr('A small payment', '小额转账'), amount: '¥200', what: tr('Mom sends Wang Fang', '妈妈转给王芳'), outcome: tr("Goes straight through; the son isn't bothered", '直接到账，不打扰儿子'), tone: 'green' },
    { key: 'large', n: '2', name: tr('A large payment', '大额转账'), amount: '¥5,000', what: tr('Mom sends Wang Fang, with her PIN', '妈妈转给王芳，已输入密码'), outcome: tr('Waits for the son’s yes', '等儿子同意才转出'), tone: 'amber' },
    { key: 'many', n: '3', name: tr('Many in a day', '一天多笔'), amount: '¥200 × 10', what: tr('Mom sends Wang Fang again and again', '妈妈连着给王芳转账'), outcome: tr('Past ¥1,000 they wait; the son is alerted', '超过 ¥1,000 要等，提醒儿子'), tone: 'red' },
  ]
  return (
    <Section title={tr('Demo: three scenarios', '演示场景')} aside={<Badge tone={ready ? 'green' : 'grey'}>{ready ? tr('Ready', '已准备') : tr('Set up first', '请先准备')}</Badge>}>
      <div className="card space-y-4 p-5 max-sm:p-4" data-testid="family-demo">
        <p className="text-sm text-ink2">{tr('Each tile plays what Mom would do on her own phone; the bank’s rules decide the rest. The son’s side shows on the family phone beside it; the main chat shows Mom’s side.',
          '每一格都是妈妈在自己手机上会做的事，其余全由银行规则决定。儿子那边的反应显示在旁边的“家人的手机”上；主聊天里是妈妈这边看到的内容。')}</p>
        <div className="flex flex-wrap gap-2">
          <button type="button" className={`btn flex-1 ${ready ? 'btn-line' : 'btn-ink'}`} disabled={!!busy} onClick={() => void prepare()}>
            {busy === 'prepare' ? tr('Setting up…', '准备中…') : ready ? tr('Set up again', '重新准备') : tr('Set up: link the son, both permissions on', '准备演示：绑定儿子，开启两项权限')}</button>
          <button type="button" className={`btn flex-1 ${ready ? 'btn-ink' : 'btn-line'}`} onClick={() => navigate('/assistant')}>{tr('Go to main chat', '去主聊天')} →</button>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          {tiles.map((t) => (
            <button key={t.key} type="button" disabled={!!busy || !ready} onClick={() => void scenario(t.key)} data-testid={`scenario-${t.key}`}
              className="flex flex-col items-start gap-1.5 rounded-tile bg-paper2 p-4 text-left transition-shadow hover:shadow-[0_0_0_2px_var(--action)] disabled:opacity-50 disabled:hover:shadow-none">
              <span className="flex w-full items-center gap-2">
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-[var(--action)] text-sm font-semibold text-[var(--action-ink)]" aria-hidden>{t.n}</span>
                <span className="font-semibold">{busy === t.key ? tr('Working…', '进行中…') : t.name}</span>
              </span>
              <span className="num text-2xl font-semibold leading-tight">{t.amount}</span>
              <span className="text-xs text-ink2">{t.what}</span>
              <Badge tone={t.tone} className="mt-1">{t.outcome}</Badge>
            </button>
          ))}
        </div>
        {done.length > 0 && <ul className="space-y-1 rounded-box bg-paper2 p-3 text-sm" aria-live="polite">{done.slice(-4).map((d, i) => <li key={i}>✓ {d}</li>)}</ul>}
        {message && <p role="alert" className="text-sm text-cinnabar">{message}</p>}
        <p className="text-xs text-ink2">{tr('Rules: a payment that needs the PIN and a code (over ¥1,000 in a day) waits for the son; 5 or more payments adding up to ¥2,000 in one day alert him. Demo accounts only.',
          '规则：需要交易密码和验证码的付款（一天累计超过 ¥1,000）要等儿子同意；一天 5 笔以上、合计 ¥2,000 以上会提醒儿子。只在演示账户里有。')}</p>
      </div>
    </Section>
  )
}

/**
 * The WeChat page: the family phone (亲情守护) on the left, the bank app's side on the right (the family demo, the
 * guardian settings, the real Mini Program and WeCom links). "IM 里说，App 里确认": a chat holds only its own token, so
 * it can ask and plan; every yes is given in the app, on the same confirm card as everywhere else.
 */
export default function Wechat() {
  const { tr, lang } = useLang()
  const { user } = useAuth()
  const qc = useQueryClient()
  const tokenKey = `ba_wechat_token_${user?.id}`
  const link = useQuery({ queryKey: ['wechat-link'], queryFn: api.wechatLink })
  const [token, setToken] = useState<string | null>(() => stored<string | null>(tokenKey, null))
  const [pin, setPin] = useState('')
  const [linking, setLinking] = useState(false)
  const [message, setMessage] = useState('')
  const ready = !!(link.data?.linked && token)
  const [offered, setOffered] = useState<string | null>(null)  // a guardian code to try on the simulated family phone

  useEffect(() => { try { localStorage.removeItem(tokenKey) } catch { /* storage unavailable */ } }, [tokenKey])  // a copy an older version left
  async function linkNow(e: FormEvent) {
    e.preventDefault()
    setLinking(true); setMessage('')
    try {
      const linked = await api.linkWechat(pin)
      keep(tokenKey, linked.token); setToken(linked.token); setPin('')
      void qc.invalidateQueries({ queryKey: ['wechat-link'] })
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setLinking(false)
    }
  }

  async function unlinkNow() {
    setLinking(true); setMessage('')
    try {
      await api.unlinkWechat()
      drop(tokenKey); setToken(null)
      void qc.invalidateQueries({ queryKey: ['wechat-link'] })
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setLinking(false)
    }
  }

  return (
    <main tabIndex={-1} className="page-content wechat-page">
      <PageHead title={tr('WeChat assistant (simulated)', '微信助手（模拟）')} />
      <section aria-labelledby="family-guardian" className="mt-2">
        <div className="card p-5 max-sm:p-4">
          <div className="flex items-start gap-3">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[var(--action)] text-[var(--action-ink)]" aria-hidden><Icon name="users" size={20} /></span>
            <div className="min-w-0">
              <h2 id="family-guardian" className="text-xl font-semibold">{tr('Family guardian', '亲情守护')}</h2>
              <p className="text-sm text-ink2">{tr('A son or daughter watches over a parent’s account from their own WeChat, with the parent’s consent.', '儿女用自己的微信守护父母的账户，一切以老人本人的同意为前提。')}</p>
            </div>
          </div>
          <ol className="mt-4 grid gap-2 sm:grid-cols-3">
            {[[tr('The parent agrees', '老人同意'), tr('In the bank app, with the PIN: bills, large-payment confirmation', '在银行 App 里用交易密码开启：看账单、大额确认')],
              [tr('The parent pays', '老人付款'), tr('Small ones go through; large ones wait; many in a day raise an alert', '小额直接到账；大额要等；一天多笔会提醒')],
              [tr('The family answers', '家人处理'), tr('Approve or decline, freeze the cards, pause payments', '同意或拒绝、冻结卡、暂停付款')]].map(([h, d], n) => (
              <li key={h} className="flex gap-2.5 rounded-box bg-paper2 p-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-[var(--action)] text-xs font-semibold text-[var(--action)]" aria-hidden>{n + 1}</span>
                <span className="min-w-0"><span className="block text-sm font-semibold">{h}</span><span className="block text-xs text-ink2">{d}</span></span>
              </li>
            ))}
          </ol>
        </div>

        <div className="mt-6 grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_380px]">
          <div className="min-w-0 space-y-8">
            <FamilyDemoSection />
            <GuardianSection onTry={setOffered} />
          </div>
          {/* the son's or daughter's phone, pinned beside the controls like a device preview */}
          <div id="family-phone" className="mx-auto w-full max-w-[400px] scroll-mt-20 lg:sticky lg:top-[calc(var(--header-h)+16px)]">
            <FamilyPhone userId={user?.id} offered={offered} />
          </div>
        </div>
      </section>

      {/* settings: linking the real chat apps, at the bottom, below the family guardian */}
      <section aria-labelledby="wechat-settings" className="mt-12 border-t border-[var(--rule)] pt-8">
        <h2 id="wechat-settings" className="mb-4 text-xl font-semibold">{tr('Settings', '设置')}</h2>
        <Notice className="mb-6" icon="chat" title={tr('The real WeChat Mini Program links under “WeChat Mini Program (real)”', '真实的微信小程序在“微信小程序（真实）”一栏绑定')}>
        {tr('Ask in WeChat, confirm in the app. In the chat you can ask and start requests; anything that moves money or changes a setting is confirmed only in the bank app.',
          'IM 里说，App 里确认。在微信里可以查询、可以发起请求；任何动钱或改设置的操作，都只能回到银行 App 里确认。')}
      </Notice>
        <div className="grid items-start gap-8 lg:grid-cols-2">
            <MiniProgramSection />
            <WecomSection />
            <Section title={tr('Link WeChat (in the bank app)', '绑定微信（在银行 App 里）')}
              aside={<Badge tone={ready ? 'green' : 'grey'}>{ready ? tr('Linked', '已绑定') : tr('Not linked', '未绑定')}</Badge>}>
              <div className="card space-y-3 p-5 max-sm:p-4">
                {ready ? <>
                  <p className="text-sm">{tr(`WeChat ID ${link.data?.openid}, linked ${link.data?.linked_at?.slice(0, 10)}.`, `微信号 ${link.data?.openid}，${link.data?.linked_at?.slice(0, 10)} 绑定。`)}</p>
                  <button type="button" className="btn btn-line text-cinnabar" disabled={linking} onClick={() => void unlinkNow()}>{tr('Unlink', '解除绑定')}</button>
                </> : <form onSubmit={linkNow} className="grid gap-2">
                  <p className="text-sm text-ink2">{link.data?.linked
                    ? tr('Linked in another tab or on another device. Linking here replaces it.', '已在其他标签页或设备上绑定；在这里绑定会替换它。')
                    : tr('Linking lets this WeChat ask about your account. Enter your transaction PIN to allow it.', '绑定后，这个微信可以查询你的账户。请输入交易密码确认。')}</p>
                  <input className="field num tracking-[0.4em]" type="password" inputMode="numeric" maxLength={6} value={pin}
                    onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} placeholder={tr('Transaction PIN', '交易密码')} aria-label={tr('Transaction PIN', '交易密码')} />
                  {user?.demo_pin && (
                    <p className="flex items-center justify-between gap-2 text-xs text-ink2">
                      {tr(`Demo account: the PIN is ${user.demo_pin}`, `演示账户：交易密码是 ${user.demo_pin}`)}
                      <button type="button" className="min-h-10 px-2 font-semibold text-[var(--action)]" onClick={() => setPin(user.demo_pin ?? '')}>{tr('Fill it in', '填入')}</button>
                    </p>
                  )}
                  <button className="btn btn-ink" disabled={linking || pin.length !== 6}>{linking ? tr('Linking…', '绑定中…') : tr('Link WeChat', '确认绑定')}</button>
                </form>}
                {message && <p role="alert" className="text-sm text-cinnabar">{message}</p>}
              </div>
            </Section>

            <div className="lg:col-span-2"><Section title={tr('What the WeChat assistant can and can’t do', '微信助手能做什么、不能做什么')}>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="card space-y-1.5 p-5 text-sm max-sm:p-4">
                  <p className="mb-1 font-semibold text-jade">{tr('Can', '可以')}</p>
                  <p>· {tr('Answer questions: balances, spending, unusual charges', '查询：余额、账单、异常交易')}</p>
                  <p>· {tr('Start requests: transfers, card changes, a birthday plan', '发起请求：转账、卡片设置、生日计划')}</p>
                  <p>· {tr('Ask you to choose when something is unclear', '有歧义时让你选择')}</p>
                </div>
                <div className="card space-y-1.5 p-5 text-sm max-sm:p-4">
                  <p className="mb-1 font-semibold text-cinnabar">{tr('Can’t', '不可以')}</p>
                  <p>· {tr('Approve anything: every yes is given in the bank app, with your PIN and an SMS code when the rules say so', '确认任何操作：都要回到银行 App，按规则输入交易密码和短信验证码')}</p>
                  <p>· {tr('Show full card or phone numbers: they are masked in the chat', '显示完整卡号和手机号：聊天里一律脱敏')}</p>
                  <p>· {tr('Work while the safety lock is on, or after you unlink', '安全锁开启或解除绑定后继续使用')}</p>
                </div>
              </div>
            </Section></div>
        </div>
      </section>
    </main>
  )
}
