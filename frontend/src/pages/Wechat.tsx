import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorText } from '../api/client'
import { useLang } from '../i18n'
import { Badge, LoadError, PageHead, Section } from '../components/bits'
import { useAuth } from '../lib/auth'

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
    <details className="rounded-box border border-rule bg-card p-5">
      <summary className="cursor-pointer font-semibold">{tr('WeCom connection · optional', '企业微信绑定 · 可选')}</summary>
      <div className="mt-4">
    <Section title={tr('WeCom assistant', '企业微信助手')} aside={state}>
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
          <button className="btn btn-ink" disabled={busy || pin.length !== 6}>{busy ? tr('Getting a code…', '获取中…') : tr('Get connection code', '获取绑定码')}</button>
        </form>}
        {message && <p role="alert" className="text-sm text-cinnabar">{message}</p>}
      </div>
    </Section>
      </div>
    </details>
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
  if (link.isError) return <LoadError retry={() => void link.refetch()} />
  if (!data) return <p role="status" className="py-6 text-sm text-ink2">{tr('Loading your connection…', '正在读取绑定状态…')}</p>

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
    <Section title={tr('Connect your Mini Program', '绑定你的小程序')} aside={state}>
      <div className="card space-y-3 p-5 max-sm:p-4" data-testid="mini-program">
        {data.linked ? <>
          <p className="text-sm">{tr(`Linked, ${data.linked_at?.slice(0, 10)}${data.verified_by_wechat ? `, WeChat account ${data.openid}` : ' (test connection: WeChat has not verified the account)'}. Ask Foxy in the Mini Program: anything that needs your OK comes with a link back to this app.`,
            `已绑定（${data.linked_at?.slice(0, 10)}${data.verified_by_wechat ? `，微信账号 ${data.openid}` : '，测试连接：微信尚未核实账号'}）。在小程序里问小狐：需要确认的操作会给你一个链接回到 App。`)}</p>
          <button type="button" className="btn btn-line text-cinnabar" disabled={busy} onClick={() => void unlink()}>{tr('Unlink', '解除绑定')}</button>
        </> : code ? <>
          <p className="text-sm">{tr('In the Mini Program “中联银行小狐”, enter this link code:', '在「中联银行小狐」小程序里输入这个绑定码：')}</p>
          <p className="num rounded-box bg-paper2 px-4 py-3 text-center text-3xl font-semibold tracking-[0.3em]">{code.code}</p>
          <p className="text-xs text-ink2">{tr(`Works once, until ${until}. This page updates when it's used.`, `只能用一次，${until} 前有效。用过之后这里会自动更新。`)}</p>
          <button type="button" className="btn btn-line" onClick={() => setCode(null)}>{tr('Cancel', '取消')}</button>
        </> : <form onSubmit={getCode} className="grid gap-2">
          <p className="text-sm text-ink2">{tr('Enter your transaction PIN to create a one-time code. Enter that code in “中联银行小狐” in WeChat.',
            '输入交易密码生成一次性绑定码，再到微信「中联银行小狐」小程序中输入该码。')}</p>
          <input className="field num tracking-[0.4em]" type="password" inputMode="numeric" maxLength={6} value={pin}
            onChange={(e) => setPin(e.target.value.replace(/\D/g, ''))} placeholder={tr('Transaction PIN', '交易密码')} aria-label={tr('Transaction PIN for the Mini Program', '小程序绑定用的交易密码')} />
          {user?.demo_pin && (
            <p className="flex items-center justify-between gap-2 text-xs text-ink2">
              {tr(`Demo account: the PIN is ${user.demo_pin}`, `演示账户：交易密码是 ${user.demo_pin}`)}
              <button type="button" className="min-h-10 px-2 font-semibold text-[var(--action)]" onClick={() => setPin(user.demo_pin ?? '')}>{tr('Fill it in', '填入')}</button>
            </p>
          )}
          <button className="btn btn-ink" disabled={busy || pin.length !== 6}>{busy ? tr('Getting a code…', '获取中…') : tr('Get connection code', '获取绑定码')}</button>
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
function GuardianSection() {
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
        {list.isError && <LoadError retry={() => void list.refetch()} />}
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


/** The customer connects the real Mini Program here. Family access is a separate, optional permission. */
export default function Wechat() {
  const { tr } = useLang()
  const [familyOpen, setFamilyOpen] = useState(false)
  return (
    <main tabIndex={-1} className="page-content wechat-page">
      <PageHead title={tr('WeChat', '微信')} />
      <div className="mx-auto max-w-3xl space-y-6">
        <div className="space-y-3">
          <h2 className="text-xl font-semibold">{tr('Take Foxy with you', '在微信里使用小狐')}</h2>
          <p className="text-sm text-ink2">{tr('Ask questions in the Mini Program. Review and confirm banking actions in this app.', '在小程序里咨询和发起请求，回到银行 App 核对并确认操作。')}</p>
          <ol className="grid gap-2 text-sm sm:grid-cols-3">
            {[tr('1. Get a code here', '1. 在这里获取绑定码'), tr('2. Open the Mini Program', '2. 打开微信小程序'), tr('3. Enter the code there', '3. 在小程序中输入绑定码')].map(step =>
              <li key={step} className="rounded-tile bg-paper2 px-3 py-3">{step}</li>)}
          </ol>
        </div>
        <MiniProgramSection />
        <section className="rounded-box border border-rule bg-card">
          <button type="button" className="flex min-h-14 w-full items-center justify-between gap-4 p-5 text-left"
            aria-expanded={familyOpen} aria-controls="family-setup" onClick={() => setFamilyOpen(open => !open)}>
            <span><span className="block font-semibold">{tr('Family protection', '亲情守护')}</span>
              <span className="mt-1 block text-sm text-ink2">{tr('Optional · invite someone you trust to receive safety alerts.', '可选 · 邀请信任的家人接收安全提醒。')}</span></span>
            <span aria-hidden="true" className="text-xl text-ink2">{familyOpen ? '−' : '+'}</span>
          </button>
          {familyOpen && <div id="family-setup" className="border-t border-rule p-4 sm:p-5">
            <p className="mb-4 text-sm text-ink2">{tr('This invitation is for your family member’s phone. You do not need it to connect your own Mini Program.', '这个邀请码用于家人的手机，绑定你自己的小程序不需要它。')}</p>
            <GuardianSection />
          </div>}
        </section>
        <WecomSection />
        <p className="text-xs leading-relaxed text-ink2">{tr('Your PIN stays in the bank app. A connection code links the Mini Program; it does not approve payments. You can unlink at any time.', '交易密码只在银行 App 中输入。绑定码只用于连接小程序，不用于批准付款；你可以随时解除绑定。')}</p>
      </div>
    </main>
  )
}
