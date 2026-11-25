import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { SendHorizontal } from 'lucide-react'
import { api, ApiError, errorText, wechatSay } from '../api/client'
import type { WechatReply } from '../api/types'
import { useLang } from '../i18n'
import { Badge, Notice, PageHead, Section, TierTag } from '../components/bits'
import { Icon } from '../components/Icon'
import { FOXY, Foxy } from '../components/Foxy'
import { useAuth } from '../lib/auth'
import { FamilyPhone } from '../components/FamilyPhone'

type Line = { id: number; from: 'me' | 'bank' | 'note' | 'family'; reply?: WechatReply; text?: string; title?: string }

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
 * and can freeze the cards, pause Foxy or stop a delayed transfer. Never balances, never an approval, never money moved.
 * The customer invites them here with the PIN (a one-time code) and can end it any time.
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
    <Section title={tr('Family guardian', '亲情守护')} aside={items.length ? <Badge tone="green">{tr(`${items.length} watching`, `${items.length} 位家人`)}</Badge> : <Badge tone="grey">{tr('Off', '未开启')}</Badge>}>
      <div className="card space-y-3 p-5 max-sm:p-4" data-testid="guardians">
        <p className="text-sm text-ink2">{tr('A family member, on their own WeChat, is told at once if a scam reaches you, a payment looks risky or Foxy locks itself, and can freeze your cards, pause payments through Foxy or stop a delayed transfer for you. They never see your balance, never approve and never move money.',
          '家人在自己的微信里守护你：遇到诈骗话术、有风险的付款或安全锁时，家人马上知道，可以帮你冻结卡、暂停小狐付款、撤销还没到账的转账。家人看不到你的余额，不能替你确认，也不能动你的钱。')}</p>
        {items.map((g) => (
          <div key={g.id} className="flex items-center justify-between gap-2 rounded-box bg-paper2 px-3 py-2">
            <span className="text-sm font-semibold">{named(g.label)}<span className="ml-2 text-xs font-normal text-ink2">{tr(`since ${g.linked_at.slice(0, 10)}`, `${g.linked_at.slice(0, 10)} 起`)}</span></span>
            <button type="button" className="min-h-10 px-2 text-sm font-semibold text-cinnabar" disabled={busy} onClick={() => void remove(g.id)}>{tr('End', '结束守护')}</button>
          </div>
        ))}
        {code ? <>
          <p className="text-sm">{tr(`Ask your ${named(label).toLowerCase()} to open the “中联银行小狐” Mini Program on their own phone → Settings → Family guardian, and enter:`, `请${label}在自己手机上打开「中联银行小狐」小程序 → 设置 → 亲情守护，输入这个守护码：`)}</p>
          <p className="num rounded-box bg-paper2 px-4 py-3 text-center text-3xl font-semibold tracking-[0.3em]">{code.code}</p>
          <p className="text-xs text-ink2">{tr(`Works once, until ${until}. This page updates when it's used.`, `只能用一次，${until} 前有效。用过之后这里会自动更新。`)}</p>
          <button type="button" className="btn btn-ink" onClick={() => { onTry(code.code); document.getElementById('family-phone')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}>
            {tr('Try it here: use this code on the family phone', '在这里试试：把守护码填到“家人的手机”')}</button>
          <button type="button" className="btn btn-line" onClick={() => setCode(null)}>{tr('Cancel', '取消')}</button>
        </> : <form onSubmit={invite} className="grid gap-2">
          <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label={tr('Who', '是谁')}>
            {GUARDIAN_LABELS.map(([zh, en]) => (
              <button key={zh} type="button" role="radio" aria-checked={label === zh} onClick={() => setLabel(zh)}
                className={`btn shrink-0 px-3 py-1 text-sm ${label === zh ? 'btn-ink' : 'btn-line'}`}>{tr(en, zh)}</button>
            ))}
          </div>
          <input className="field num tracking-[0.4em]" type="password" inputMode="numeric" maxLength={6} value={pin}
            onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} placeholder={tr('Transaction PIN', '交易密码')} aria-label={tr('Transaction PIN to invite a family guardian', '邀请家人守护用的交易密码')} />
          {user?.demo_pin && (
            <p className="flex items-center justify-between gap-2 text-xs text-ink2">
              {tr(`Demo account: the PIN is ${user.demo_pin}`, `演示账户：交易密码是 ${user.demo_pin}`)}
              <button type="button" className="min-h-10 px-2 font-semibold text-[var(--action)]" onClick={() => setPin(user.demo_pin ?? '')}>{tr('Fill it in', '填入')}</button>
            </p>
          )}
          <button className="btn btn-ink" disabled={busy || pin.length !== 6}>{busy ? tr('Getting a code…', '获取中…') : tr('Invite a family guardian', '邀请家人守护')}</button>
        </form>}
        {message && <p role="alert" className="text-sm text-cinnabar">{message}</p>}
      </div>
    </Section>
  )
}

/**
 * The WeChat assistant, simulated: the chat on the left stands in for the WeChat Mini Program, the panel on the right
 * is the bank app. "IM 里说，App 里确认": the chat holds only its own token, so it can ask and plan; every yes is
 * given in the app, on the same confirm card as everywhere else.
 */
export default function Wechat() {
  const { tr, lang } = useLang()
  const { user } = useAuth()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const tokenKey = `ba_wechat_token_${user?.id}`
  const chatKey = `ba_wechat_chat_${user?.id}`
  const link = useQuery({ queryKey: ['wechat-link'], queryFn: api.wechatLink })
  const [token, setToken] = useState<string | null>(() => stored<string | null>(tokenKey, null))
  const [lines, setLines] = useState<Line[]>(() => stored<Line[]>(chatKey, []))
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [pin, setPin] = useState('')
  const [linking, setLinking] = useState(false)
  const [message, setMessage] = useState('')
  const log = useRef<HTMLDivElement>(null)
  const ready = !!(link.data?.linked && token)
  const [offered, setOffered] = useState<string | null>(null)  // a guardian code to try on the simulated family phone

  useEffect(() => { keep(chatKey, lines.slice(-60)) }, [chatKey, lines])
  useEffect(() => { try { localStorage.removeItem(tokenKey) } catch { /* storage unavailable */ } }, [tokenKey])  // a copy an older version left
  // the chat scrolls inside its box and the page stays put: moving the page would jump it on opening and push the
  // input you just used under the tab bar
  useEffect(() => { if (log.current) log.current.scrollTop = log.current.scrollHeight }, [lines, busy])

  const add = (...more: Omit<Line, 'id'>[]) => setLines((all) => [...all, ...more.map((l, i) => ({ ...l, id: Date.now() + i }))])

  // 亲情守护: what the family did for this customer (froze the cards, paused payments, stopped a transfer) shows in the
  // chat within seconds, as in the Mini Program. The first look only notes what is already there.
  const notes = useQuery({ queryKey: ['notifications', lang], queryFn: () => api.notifications(lang), enabled: ready, refetchInterval: ready ? 4000 : false })
  const noted = useRef<Set<string> | null>(null)
  useEffect(() => {
    const family = (notes.data?.items ?? []).filter((n) => n.kind === 'guardian')
    if (!notes.data) return
    if (noted.current) {
      const added = family.filter((n) => !noted.current!.has(n.id)).reverse()
      if (added.length) add(...added.map((n) => ({ from: 'family' as const, title: n.title, text: n.body })))
    }
    noted.current = new Set(family.map((n) => n.id))
  }, [notes.data])  // add is a fresh function each render; only new notes matter

  async function say(words: string) {
    const clean = words.trim()
    if (!clean || !token || busy) return
    setText('')
    add({ from: 'me', text: clean })
    setBusy(true)
    try {
      const replies = await wechatSay(token, clean, lang)
      add(...replies.map((reply) => ({ from: 'bank' as const, reply })))
    } catch (err) {
      if (err instanceof ApiError && err.code === 'NOT_LINKED') {
        drop(tokenKey); setToken(null); void qc.invalidateQueries({ queryKey: ['wechat-link'] })
      }
      add({ from: 'note', text: errorText(err, lang) })
    } finally {
      setBusy(false)
    }
  }

  async function linkNow(e: FormEvent) {
    e.preventDefault()
    setLinking(true); setMessage('')
    try {
      const linked = await api.linkWechat(pin)
      keep(tokenKey, linked.token); setToken(linked.token); setPin('')
      add({ from: 'note', text: tr(`Linked to your Central Union Bank account (WeChat ID ${linked.openid}).`, `已绑定中联银行账户（微信号 ${linked.openid}）。`) })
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
      add({ from: 'note', text: tr('Unlinked: this WeChat can no longer reach your account.', '已解除绑定：这个微信不能再访问你的账户。') })
      void qc.invalidateQueries({ queryKey: ['wechat-link'] })
    } catch (err) {
      setMessage(errorText(err, lang))
    } finally {
      setLinking(false)
    }
  }

  const suggestions = [tr('How much did I spend this month?', '这个月花了多少'), tr('Any unusual charges?', '最近有没有异常交易'),
    tr('Send Mum 200', '给妈妈转200'), tr('Send Zhou Kai 800', '给周凯转800')]

  const bubble = (l: Line) => {
    if (l.from === 'me') return <p className="keep ml-auto w-fit max-w-[85%] whitespace-pre-wrap rounded-tile rounded-br-md bg-[var(--action)] px-3.5 py-2 text-body text-[var(--action-ink)]">{l.text}</p>
    if (l.from === 'note') return <p className="mx-auto max-w-[90%] text-center text-xs text-ink2">{l.text}</p>
    if (l.from === 'family') return (
      <div className="flex gap-2">
        <span className="mt-0.5 flex h-[26px] w-[26px] shrink-0 items-center justify-center rounded-full bg-[var(--action)] text-[var(--action-ink)]"><Icon name="users" size={14} /></span>
        <div className="card w-fit max-w-[85%] space-y-0.5 border-l-4 border-l-[var(--action)] !rounded-tile !rounded-tl-md px-3.5 py-2">
          <p className="text-xs font-semibold text-[var(--action)]">{tr('Family guardian', '亲情守护')}</p>
          <p className="font-semibold">{l.title}</p>
          <p className="text-sm text-ink2">{l.text}</p>
        </div>
      </div>
    )
    const r = l.reply!
    let body
    if (r.kind === 'text') body = <p className="whitespace-pre-wrap">{r.text}</p>
    else if (r.kind === 'link') body = <Link to={r.url.replace(/^\/#/, '')} className="font-semibold text-[var(--action)]">{r.text}</Link>
    else body = (
      <div className="space-y-2">
        <p className="flex items-center gap-1.5 font-semibold"><Icon name="lock" size={14} />{r.text}</p>
        <ul className="space-y-1 text-sm">{r.lines.map((x, i) => <li key={i}>· {x}</li>)}</ul>
        <p className="flex flex-wrap items-center gap-2 text-xs text-ink2"><TierTag tier={r.tier} />{tr(`Needs ${r.needs}`, `需要：${r.needs}`)}</p>
        <button type="button" className="btn btn-ink w-full py-2 text-sm" onClick={() => navigate(`/confirm/${r.plan_id}`)}>{tr('Open the bank app to confirm', '去银行 App 确认')}</button>
      </div>
    )
    return (
      <div className="flex gap-2">
        <span className="mt-0.5 shrink-0"><Foxy size={26} /></span>
        <div className="card w-fit max-w-[85%] !rounded-tile !rounded-tl-md px-3.5 py-2 text-body">{body}</div>
      </div>
    )
  }

  return (
    <main tabIndex={-1} className="page-content wechat-page">
      <PageHead title={tr('WeChat assistant (simulated)', '微信助手（模拟）')} />
      <Notice icon="chat" title={tr('The chat here simulates the WeChat Mini Program; the real one links under “WeChat Mini Program (real)”', '这里的聊天是模拟演示；真实的微信小程序在“微信小程序（真实）”一栏绑定')}>
        {tr('Ask in WeChat, confirm in the app. In the chat you can ask and start requests; anything that moves money or changes a setting is confirmed only in the bank app.',
          'IM 里说，App 里确认。在微信里可以查询、可以发起请求；任何动钱或改设置的操作，都只能回到银行 App 里确认。')}
      </Notice>

      <div className="mt-6 grid items-start gap-8 lg:grid-cols-[minmax(0,400px)_minmax(0,1fr)]">
        <div className="mx-auto w-full max-w-[400px] space-y-6">
        <section aria-label={tr('Simulated WeChat chat', '模拟的微信聊天')} className="wechat-preview overflow-hidden rounded-[28px] border border-[var(--rule)] bg-[var(--card)] shadow-[0_12px_40px_var(--shadow)]">
          <header className="flex items-center gap-2 border-b border-[var(--rule)] px-4 py-3">
            <Foxy size={24} />
            <p className="flex-1 font-semibold">{tr(`${FOXY.en}, Central Union Bank`, `${FOXY.zh}（中联银行）`)}</p>
            <Badge tone="grey">{tr('Simulated', '模拟')}</Badge>
          </header>
          <div ref={log} className="h-[460px] space-y-3 overflow-y-auto bg-paper2 px-3 py-4" aria-live="polite">
            {!ready && <p className="mx-auto max-w-[90%] text-center text-xs text-ink2">{tr('Link your bank account first, under “Link WeChat” (in the bank app).', '请先在“绑定微信”里绑定银行账户（在银行 App 里完成）。')}</p>}
            {lines.map((l) => <div key={l.id} className="msg-in">{bubble(l)}</div>)}
            {busy && <p className="flex items-center gap-2 text-sm text-ink2" role="status"><span className="typing-dots" aria-hidden><i /><i /><i /></span>{tr('Replying…', '正在回复…')}</p>}
          </div>
          <div className="border-t border-[var(--rule)] p-3">
            <div className="mb-2 flex flex-wrap gap-1.5">
              {suggestions.map((s) => <button key={s} type="button" disabled={!ready || busy} onClick={() => void say(s)} className="btn btn-line shrink-0 px-3 py-1 text-xs">{s}</button>)}
            </div>
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); void say(text) }}>
              <input className="field flex-1" value={text} maxLength={1000} disabled={!ready} onChange={(e) => setText(e.target.value)}
                placeholder={ready ? tr('Message the bank…', '给银行发消息…') : tr('Not linked yet', '尚未绑定')} aria-label={tr('Message', '消息')} />
              <button className="flex h-11 w-11 shrink-0 items-center justify-center rounded-box bg-[var(--action)] text-[var(--action-ink)] disabled:opacity-40" disabled={!ready || busy || !text.trim()} aria-label={tr('Send', '发送')}><SendHorizontal size={18} /></button>
            </form>
          </div>
        </section>
        {/* 亲情守护: the second phone, a son's or daughter's, watching over the chat above */}
        <div id="family-phone" className="scroll-mt-20"><FamilyPhone userId={user?.id} offered={offered} /></div>
        </div>

        <div className={`space-y-8 ${ready ? '' : 'max-lg:order-first'}`}>
          <GuardianSection onTry={setOffered} />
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

          <Section title={tr('What the WeChat assistant can and can’t do', '微信助手能做什么、不能做什么')}>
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
          </Section>
        </div>
      </div>
    </main>
  )
}
