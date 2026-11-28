import { Fragment, useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Mic, PanelLeftOpen, Paperclip, SendHorizontal, Square, SquarePen } from 'lucide-react'
import { api, errorText } from '../api/client'
import type { Card, UploadResult } from '../api/types'
import { useLang } from '../i18n'
import { Icon, type IconName } from '../components/Icon'
import { FOXY, Foxy } from '../components/Foxy'
import { FoxyMascot, FoxyThinking } from '../components/FoxyMascot'
import { Result } from '../components/Results'
import { ChatHistory } from '../components/ChatHistory'
import { GuardianLogMessage, useGuardianLogs } from '../components/FamilyPhone'
import { ReplyText } from '../components/ReplyText'
import { RequestModal } from '../components/Requests'
import { useAuth } from '../lib/auth'
import { useChat } from '../lib/chat'
import { seconds, stamp, yuan } from '../lib/format'
import { prepareUpload } from '../lib/upload'

/** Things to try, one per kind of task, in the words a customer would use. */
const SUGGESTIONS: [IconName, string, string, string?, string?][] = [
  ['clock', 'Plan a ¥10,000 Japan trip', '规划一万元日本旅行',
    "I plan a trip to Japan in one year, budget of 10,000 yuan, but I haven't saved any money yet. Make a plan based on my income and spending.",
    '我计划一年后去日本旅行，预算10000元，但还没存钱，请根据我平时的收入和消费习惯帮我制定计划'],
  ['trend', 'Does Nvidia fit my account?', '英伟达适合我买吗？'],
  ['wallet', 'Compare fixed and flexible deposits', '比较定期存款和灵活存款'],
  ['chart', 'Where did my money go last month?', '上个月钱都花哪了'],
  ['bell', 'Review my subscriptions for unnecessary spending', '检查我的自动续费，哪些可能重复了？'],
  ['flag', 'Anything suspicious?', '有没有可疑交易'],
]

/** Answers whose card holds the details: the chat shows only the reply's first line, its headline. */
const DATA_CARDS = new Set(['balances', 'transactions', 'spending', 'report', 'anomalies', 'subscriptions', 'cards', 'holdings', 'products', 'compare', 'analysis', 'reservations', 'safe_to_spend', 'stock_shortlist', 'subscription_review', 'upcoming'])

/** In small type under a reply: who understood the message and how long planning took (a confirm card says it itself). */
function SourceNote({ cards }: { cards: Card[] }) {
  const { tr } = useLang()
  const source = cards.find((c) => c.type === 'source')
  const review = cards.find((c) => c.interpretation?.source === 'ai')?.interpretation
  if (review) return <p className="text-[11px] text-ink2">{tr(`AI account review (${review.model}) · bank-calculated figures`, `AI 财务分析（${review.model}）· 数字由银行计算`)}</p>
  if (!source || cards.some((c) => c.type === 'approval')) return null
  const by: Record<string, [string, string]> = {
    ai: [`AI model (${source.model || 'AI'})`, `AI 模型（${source.model || 'AI'}）`],
    rules: ['Bank rules, word for word', '银行规则直接识别'],
    offline: ['Built-in rules (AI off)', '内置规则（未启用 AI）'],
    offline_fallback: ['Built-in rules (AI unavailable)', '内置规则（AI 暂不可用）'],
    followup: ['From your previous message', '按上一句补全'],
  }
  const label = by[source.by]
  if (!label) return null
  // with two models (backend app/agent/router.py): the quick one, the smart one, or the quick one handing over
  const route = source.route as { tier?: string; escalated?: boolean } | undefined
  const routed = !route?.tier ? null
    : route.escalated ? tr('quick → smart', '快速→深度')
      : route.tier === 'quick' ? tr('quick', '快速') : tr('smart', '深度')
  return <p className="text-[11px] text-ink2">{tr(label[0], label[1])}{routed ? ` · ${routed}` : ''} · {tr(`${seconds(source.ms)} s`, `用时 ${seconds(source.ms)} 秒`)}</p>
}

const WIDE = '(min-width: 1024px)'  // from here the chat list sits beside the chat; below, it is a drawer
const SIDEBAR_KEY = 'chat-history'
/** The customer scrolling, tapping or typing: from then on the chat stays where they put it. */
const TAKE_OVER = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const

function useWide() {
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches)
  useEffect(() => {
    const query = window.matchMedia(WIDE)
    const change = () => setWide(query.matches)
    query.addEventListener('change', change)
    return () => query.removeEventListener('change', change)
  }, [])
  return wide
}

function sidebarStored(): boolean {
  try { return localStorage.getItem(SIDEBAR_KEY) !== 'closed' } catch { return true }
}

interface BrowserDictation {
  lang: string
  interimResults: boolean
  continuous: boolean
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start(): void
  stop(): void
  abort(): void
}

type SpeechWindow = Window & {
  SpeechRecognition?: new () => BrowserDictation
  webkitSpeechRecognition?: new () => BrowserDictation
}
const speechWindow = typeof window === 'undefined' ? undefined : window as SpeechWindow
const Recognition = speechWindow?.SpeechRecognition ?? speechWindow?.webkitSpeechRecognition

export default function Assistant() {
  const { tr, lang } = useLang()
  const { user } = useAuth()
  const { conversationId, messages, pending, error, send, escalated, newConversation, openConversation, reload } = useChat()
  // 亲情守护 on stage: the son's phone's logs, as messages in this chat (only in a tab where his phone is linked)
  const family = useGuardianLogs(user?.id)
  const qc = useQueryClient()
  const notes = useQuery({ queryKey: ['notifications', lang], queryFn: () => api.notifications(lang), refetchInterval: 6000 })
  const chats = useQuery({ queryKey: ['conversations'], queryFn: api.conversations, refetchInterval: 6000 })  // chats started in the Mini Program appear too
  const wide = useWide()
  const [pinned, setPinned] = useState(sidebarStored)  // the desktop choice, remembered
  const [drawer, setDrawer] = useState(false)  // the phone drawer, closed on every visit
  const open = wide ? pinned : drawer
  const drawerStart = useRef<HTMLButtonElement>(null)
  const [params, setParams] = useSearchParams()
  const [text, setText] = useState('')
  // the reply whose decision trail is open: its plan, and the request it answered
  const [trail, setTrail] = useState<{ planId: string; request: string; created_at: string } | null>(null)
  const [attachment, setAttachment] = useState<UploadResult | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState('')
  const [voice, setVoice] = useState<'idle' | 'listening' | 'stopping'>('idle')
  const [voiceError, setVoiceError] = useState('')
  const recorder = useRef<BrowserDictation | null>(null)
  const stopTimer = useRef<number | undefined>(undefined)
  useEffect(() => {
    setVoice('idle')
    setVoiceError('')
    return () => {
      window.clearTimeout(stopTimer.current)
      const active = recorder.current
      recorder.current = null
      active?.abort()
    }
  }, [conversationId])
  const [hint, setHint] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const bar = useRef<HTMLDivElement>(null)
  const seen = useRef<string>()  // the last message the chat has been brought to
  const asked = useRef(false)

  // a sentence tapped on the landing page arrives as ?ask=… and is sent; a page's action arrives as ?hint=…,
  // an example that waits in the empty box for the customer's own words
  useEffect(() => {
    const ask = params.get('ask')
    const example = params.get('hint')
    const sharedChat = params.get('conversation')
    if (sharedChat) {
      setParams({}, { replace: true })
      void openConversation(sharedChat)
    } else if (ask && !asked.current) {
      asked.current = true
      setParams({}, { replace: true })
      void send(ask)
    } else if (example) {
      setHint(example)
      setParams({}, { replace: true })
      box.current?.focus()
    }
  }, [params, setParams, send, openConversation])
  // a message sent or a reply arriving brings the chat down to it and keeps it there while its cards load and grow; a reply
  // taller than the screen stops with its first line under the title bar (the confirm card's buttons stay in reach anyway)
  useEffect(() => {
    const last = messages[messages.length - 1]
    const at = messages.findIndex((m) => m.id === seen.current)
    seen.current = last?.id
    if (!last && !pending) return
    // the newest reply: what came in since the last look or, when the whole list is new, what follows the last question
    const since = at >= 0 ? at + 1 : messages.map((m) => m.role).lastIndexOf('user') + 1
    const reply = pending ? undefined : messages.slice(since).find((m) => m.role !== 'user') ?? last
    const place = () => {
      const end = document.documentElement.scrollHeight - window.innerHeight
      const shown = reply && log.current?.querySelector<HTMLElement>(`[data-msg="${CSS.escape(reply.id)}"]`)
      if (!shown) return window.scrollTo(0, end)
      // where it sits in the layout, not on screen: messages and the page itself rise into place as they appear
      let top = 0
      for (let node: HTMLElement | null = shown; node; node = node.offsetParent as HTMLElement | null) top += node.offsetTop
      const head = bar.current ? parseFloat(getComputedStyle(bar.current).top) + bar.current.offsetHeight : 0
      window.scrollTo(0, Math.min(end, top - head - 12))
    }
    place()
    const watcher = new ResizeObserver(place)
    if (log.current) watcher.observe(log.current)
    // capture, so the key or tap that sent this message, still on its way up, doesn't end the following at once
    const stop = () => {
      watcher.disconnect()
      for (const name of TAKE_OVER) window.removeEventListener(name, stop, true)
    }
    for (const name of TAKE_OVER) window.addEventListener(name, stop, { capture: true, passive: true })
    return stop
  }, [messages, pending])

  // the phone drawer: focus moves in, Escape closes it, the page behind stays still
  useEffect(() => {
    if (wide || !drawer) return
    drawerStart.current?.focus()
    const escape = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') setDrawer(false) }
    const overflow = document.body.style.overflow
    document.addEventListener('keydown', escape)
    document.body.style.overflow = 'hidden'
    return () => { document.removeEventListener('keydown', escape); document.body.style.overflow = overflow }
  }, [wide, drawer])

  const showHistory = (value: boolean) => {
    if (!wide) return setDrawer(value)
    setPinned(value)
    try { localStorage.setItem(SIDEBAR_KEY, value ? 'open' : 'closed') } catch { /* storage blocked: the choice lasts this visit */ }
  }
  const pick = (id: string) => {
    if (!wide) setDrawer(false)
    if (id !== conversationId) void openConversation(id)
  }
  const fresh = () => {
    if (!wide) setDrawer(false)
    void newConversation()
  }
  const remove = async (id: string) => {
    try {
      await api.hideConversation(id)
      if (id === conversationId) await newConversation()
    } finally {
      void qc.invalidateQueries({ queryKey: ['conversations'] })
    }
  }

  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    if (recorder.current || (!text.trim() && !attachment)) return
    const value = text.trim() || tr('What does this receipt say?', '这张小票多少钱')
    setText('')
    const id = attachment?.id
    setAttachment(null)
    void send(value, id)
  }
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()  // otherwise the newline lands in the emptied box
      submit()
    }
  }
  async function attach(file: File | undefined) {
    if (!file) return
    setUploading(true)
    setUploadError('')
    try {
      setAttachment(await api.upload(await prepareUpload(file)))
    } catch (err) {
      setUploadError(err instanceof Error && 'code' in err && (err.code === 'too_big' || err.code === 'wrong_type')
        ? tr('Use a PDF, PNG or JPG under 5 MB.', '请使用 5 MB 以内的 PDF、PNG 或 JPG。') : errorText(err, lang))
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }
  /** Voice input where the browser offers speech recognition; the words land in the box to check before sending. */
  function listen() {
    const active = recorder.current
    if (active) {
      if (voice === 'stopping') return
      setVoice('stopping')
      // Allow the final words to arrive, even if the browser delays its end event.
      stopTimer.current = window.setTimeout(() => {
        if (recorder.current !== active) return
        recorder.current = null
        active.abort()
        setVoice('idle')
      }, 1500)
      active.stop()
      return
    }
    if (!Recognition || pending) return
    const recognition = new Recognition()
    const prefix = text && !/\s$/.test(text) && lang !== 'zh' ? text + ' ' : text
    const finish = () => {
      if (recorder.current !== recognition) return
      window.clearTimeout(stopTimer.current)
      recorder.current = null
      setVoice('idle')
    }
    recognition.lang = lang === 'zh' ? 'zh-CN' : 'en-US'
    recognition.continuous = true
    recognition.interimResults = true
    recognition.onresult = event => {
      if (recorder.current !== recognition) return
      const words = Array.from(event.results, result => result[0].transcript).join('')
      if (words) setText((prefix + words).slice(0, 2000))
    }
    recognition.onend = finish
    recognition.onerror = event => {
      if (recorder.current !== recognition) return
      if (event.error !== 'aborted' && event.error !== 'no-speech') {
        setVoiceError(event.error === 'not-allowed'
          ? tr('Allow microphone access in your browser to dictate.', '请在浏览器中允许使用麦克风。')
          : tr('Voice input was interrupted. Tap the mic to try again.', '语音输入中断，请点麦克风重试。'))
      }
      finish()
    }
    recorder.current = recognition
    setVoiceError('')
    setVoice('listening')
    try { recognition.start() } catch {
      finish()
      setVoiceError(tr('Could not start the microphone. Try again.', '麦克风未能启动，请重试。'))
    }
  }

  const micLabel = voice === 'idle' ? tr('Start dictation', '开始语音输入') : tr('Stop dictation', '停止语音输入')
  const name = user?.name ?? ''
  const tips = (notes.data?.items ?? []).filter((n) => n.suggestion && !n.read && !n.conversation_id).slice(0, 2)
  const title = chats.data?.items.find((c) => c.id === conversationId)?.title || messages.find((m) => m.role === 'user')?.text || ''
  const history = (first?: typeof drawerStart) => (
    <ChatHistory items={chats.data?.items} active={conversationId} busy={!!pending} first={first}
      onPick={pick} onNew={fresh} onRemove={(id) => void remove(id)} onClose={() => showHistory(false)} />
  )

  // a payment waiting on the son whose card is in this chat gets his 同意 / 拒绝 inside that card: no second copy here
  const cardsHere = new Set(messages.map((m) => m.plan_id).filter(Boolean))
  const logsAfter = (at: string, index: number) => family.token ? [...family.items].reverse()
    .filter((a) => !(a.kind === 'confirm_request' && a.plan_id && cardsHere.has(a.plan_id)))
    .filter((a) => a.at > at && (index === messages.length - 1 || a.at <= messages[index + 1].at))
    .map((a) => <GuardianLogMessage key={a.id} a={a} token={family.token!} who={family.who} state={family.state} onDone={() => { void family.refetch(); void reload() }} />) : null

  return (
    <main tabIndex={-1} className="page-content assistant-page !max-w-[1280px]">
      <div className="flex items-start gap-6">
      {wide && open && (
        <aside className="sticky top-[calc(var(--header-h)+16px)] flex max-h-[calc(100dvh-var(--header-h)-2rem)] w-64 shrink-0 flex-col card">{history()}</aside>
      )}
      {!wide && open && <>
        <div className="fade-in fixed inset-0 z-40 bg-black/40" onClick={() => setDrawer(false)} aria-hidden />
        <aside role="dialog" aria-modal="true" aria-label={tr('Chat history', '对话记录')} className="drawer-in fixed inset-y-0 left-0 z-50 flex w-[85vw] max-w-[320px] flex-col bg-paper shadow-[0_0_40px_var(--shadow)]">{history(drawerStart)}</aside>
      </>}

      <div className="mx-auto flex min-h-[calc(100dvh-210px)] w-full min-w-0 max-w-3xl flex-1 flex-col">
        {(!open || messages.length > 0) && (
          <div ref={bar} className="sticky top-[var(--header-h)] z-10 -mx-1 flex min-h-[52px] items-center gap-2 bg-bg px-1 py-2">
            {!open && (
              <button type="button" onClick={() => showHistory(true)} aria-expanded={false} aria-label={tr('Show chat history', '展开对话记录')} title={tr('Chat history', '对话记录')}
                className="flex h-11 w-11 shrink-0 items-center justify-center rounded-box border border-rule text-ink2 hover:bg-paper2">
                <PanelLeftOpen size={18} />
              </button>
            )}
            {messages.length > 0 && <h1 className="min-w-0 flex-1 truncate !text-base !font-semibold !tracking-normal" title={title}>{title}</h1>}
            {messages.length > 0 && !open && (
              <button type="button" className="btn btn-line shrink-0 gap-1.5 whitespace-nowrap py-1.5 text-sm" onClick={fresh} disabled={!!pending}>
                <SquarePen size={15} />{tr('New chat', '新对话')}
              </button>
            )}
          </div>
        )}

        <div ref={log} className="flex-1 space-y-5 py-5" aria-live="polite">
          {(notes.data?.items ?? []).filter(n => n.kind === 'market' && !n.read && n.conversation_id && n.conversation_id !== conversationId).slice(0, 3).map(n => (
            <button key={n.id} type="button" disabled={!!pending} onClick={() => void openConversation(n.conversation_id!)} className="card flex w-full items-center justify-between gap-3 p-4 text-left">
              <span className="min-w-0 text-sm font-semibold">{n.title}</span><span className="shrink-0 text-sm text-[var(--action)]">{tr('Open alert chat', '打开提醒对话')} →</span>
            </button>
          ))}
          {messages.length === 0 && !pending && !family.items.length && (
            <div className="pt-6">
              <div className="foxy-greeting flex items-center gap-4">
                <FoxyMascot variant="idle" size={56} className="shrink-0" />
                <h1 className="cond keep text-[2rem] font-semibold leading-tight">{name ? tr(`Hi ${name}, I'm ${FOXY.en}. What would you like to plan or understand?`, `${name}，你好，我是${FOXY.zh}。今天想规划什么，或了解什么？`) : tr(`I'm ${FOXY.en}. What would you like to plan or understand?`, `我是${FOXY.zh}，今天想规划什么，或了解什么？`)}</h1>
              </div>
              {tips.length > 0 && (
                <div className="mt-6 space-y-2">
                  {tips.map((n) => (
                    <button key={n.id} type="button" disabled={!!pending} onClick={() => void send(n.suggestion!)} className="card flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-field">
                      <Icon name={n.kind === 'anomaly' ? 'flag' : n.kind === 'birthday' ? 'clock' : 'bell'} size={18} className="mt-0.5 shrink-0 text-[var(--action)]" />
                      <span className="min-w-0"><span className="block font-semibold">{n.title}</span><span className="block text-sm text-ink2">{n.suggestion}</span></span>
                    </button>
                  ))}
                </div>
              )}
              <div className="mt-6 flex flex-wrap gap-2">
                {SUGGESTIONS.map(([icon, en, zh, promptEn, promptZh]) => (
                  <button key={zh} type="button" disabled={!!pending} onClick={() => void send(lang === 'zh' ? (promptZh ?? zh) : (promptEn ?? en))} className="card flex min-h-10 items-center gap-2 !rounded-full px-4 py-2 text-left text-body font-medium hover:bg-field">
                    <Icon name={icon} size={16} className="shrink-0 text-[var(--action)]" />
                    <span>{lang === 'zh' ? zh : en}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {family.token && [...family.items].reverse().filter((a) => !messages.length || a.at <= messages[0].at).map((a) => (
            <GuardianLogMessage key={a.id} a={a} token={family.token!} who={family.who} state={family.state} onDone={() => { void family.refetch(); void reload() }} />
          ))}
          {messages.map((m, index) => <Fragment key={m.id}>{((): ReactNode => {
            if (m.role === 'user') {
              const file = m.cards.find((c) => c.type === 'attachment')
              return (
                <div key={m.id} data-msg={m.id} className="msg-in-user ml-auto flex w-fit max-w-[85%] flex-col items-end gap-1.5" title={stamp(m.at)}>
                  {file && <img src={file.preview} alt={tr('Attached receipt', '附带的小票')} className="h-28 ruled bg-white object-contain" />}
                  <p className="keep whitespace-pre-wrap rounded-tile rounded-br-md bg-[var(--action)] px-4 py-2.5 text-body text-[var(--action-ink)]">{m.text}</p>
                </div>
              )
            }
            if (m.role === 'system') return <p key={m.id} data-msg={m.id} className="msg-in mx-auto max-w-[90%] text-center text-xs text-ink2">{m.text}</p>
            const resultCards = m.cards.filter(card => card.type !== 'receipt')
            const shortlist = resultCards.find(card => card.type === 'stock_shortlist')
            const wallet = resultCards.find(card => card.type === 'wallet_insight')
            const orderedCards = wallet ? [wallet, ...resultCards.filter(card => card !== wallet)] : shortlist ? [shortlist, ...resultCards.filter(card => card !== shortlist)] : resultCards
            const savingsOnly = m.cards.some(c => ['savings_plan', 'market_analysis'].includes(c.type)) &&
              m.cards.every(c => ['savings_plan', 'market_analysis', 'receipt', 'source'].includes(c.type))
            return (
              <div key={m.id} data-msg={m.id} className="msg-in flex gap-2.5" title={stamp(m.at)}>
                <span className="mt-0.5 shrink-0">{m.role === 'operator' ? <span className="agent-avatar !h-7 !w-7"><Icon name="users" size={14} /></span> : <Foxy size={28} />}</span>
                <div className="min-w-0 flex-1 space-y-2.5">
                  {m.role === 'operator' && <p className="text-xs font-semibold text-ink2">{tr('Bank staff', '人工客服')}</p>}
                  {m.text && !savingsOnly && !wallet && <div className="bot-bubble card w-fit max-w-full !rounded-tile !rounded-tl-md px-4 py-2.5"><ReplyText text={m.cards.some((c) => DATA_CARDS.has(c.type)) ? m.text.split('\n')[0].replace(/[:：]\s*$/, '') : m.text} /></div>}
                  {orderedCards.map((card, i) => wallet && ['transactions', 'report', 'spending', 'analysis', 'balances', 'holdings'].includes(card.type)
                    ? <details key={`${m.id}-${i}`} className="card p-3"><summary className="cursor-pointer text-sm font-semibold text-ink2">{tr('Detailed breakdown and records', '详细分类和记录')}</summary><div className="mt-3"><Result card={card} /></div></details>
                    : <Result key={`${m.id}-${i}`} card={card} contextShown={!!wallet} explanation={savingsOnly || card.type === 'wallet_insight' ? m.text : undefined} />)}
                  <SourceNote cards={m.cards} />
                  {m.role === 'assistant' && m.plan_id && (
                    <button type="button" className="text-[11px] font-semibold text-ink2 underline decoration-dotted underline-offset-2 hover:text-ink"
                            onClick={() => {
                              const asked = messages.slice(0, index).reverse().find((x) => x.role === 'user')
                              setTrail({ planId: m.plan_id!, request: asked?.text ?? '', created_at: m.at })
                            }}>
                      {tr('How this was decided', '怎么决定的')}
                    </button>
                  )}
                </div>
              </div>
            )
          })()}{logsAfter(m.at, index)}</Fragment>)}
          {pending && <>
            <p className="msg-in-user keep ml-auto w-fit max-w-[85%] rounded-tile rounded-br-md bg-[var(--action)] px-4 py-2.5 text-body text-[var(--action-ink)] opacity-70">{pending}</p>
            <FoxyThinking />
          </>}
          {error && <p role="alert" className="text-sm font-semibold text-cinnabar">{error}</p>}
        </div>

        <form onSubmit={submit} className="sticky bottom-[var(--tabbar-h)] -mx-1 bg-bg px-1 pb-4 pt-2">
          {escalated && <p className="mb-2 text-xs font-semibold text-ink2">{tr('A member of bank staff is handling this conversation.', '人工客服正在处理本次对话。')}</p>}
          {attachment && (
            <div className="card mb-2 flex items-center gap-3 p-2">
              {attachment.preview && <img src={attachment.preview} alt="" className="h-12 w-12 rounded-[4px] bg-white object-contain" />}
              <div className="min-w-0 flex-1 text-sm">
                <p className="truncate font-semibold">{attachment.reading.merchant || tr('Receipt', '小票')}</p>
                <p className="text-xs text-ink2">{attachment.reading.total_fen !== null ? `${tr('Total', '合计')} ${yuan(attachment.reading.total_fen)}` : tr("Couldn't read a total", '未读出金额')}</p>
                {attachment.flags.length > 0 && <p className="text-xs font-semibold text-cinnabar">{tr('This file has hidden text or instructions. They will be ignored, and anything based on it will need your PIN and a code.', '这个文件里有隐藏文字或指令，会被忽略；基于它的操作需要交易密码和验证码。')}</p>}
              </div>
              <button type="button" onClick={() => setAttachment(null)} className="rounded-box px-2 py-1 text-ink2 hover:bg-paper2" aria-label={tr('Remove attachment', '移除附件')}>✕</button>
            </div>
          )}
          {voiceError && <p role="alert" className="mb-2 text-xs text-cinnabar">{voiceError}</p>}
          {uploadError && <p role="alert" className="mb-2 text-xs font-semibold text-cinnabar">{uploadError}</p>}
          <div className="flex items-end gap-2 rounded-tile border border-rule2 bg-card p-1.5 shadow-[0_6px_24px_var(--shadow)] focus-within:border-[var(--action)]">
            <input ref={fileRef} type="file" accept=".pdf,.png,.jpg,.jpeg" className="sr-only" aria-label={tr('Attach a receipt', '添加小票')} onChange={(e) => void attach(e.target.files?.[0])} />
            <button type="button" onClick={() => fileRef.current?.click()} disabled={uploading} className="flex h-10 w-10 shrink-0 items-center justify-center rounded-box text-ink2 hover:bg-paper2" aria-label={tr('Attach a receipt', '添加小票')} title={tr('Attach a receipt photo or PDF', '添加小票照片或 PDF')}>
              <Paperclip size={18} className={uploading ? 'step-live' : ''} />
            </button>
            {Recognition && (
              <button type="button" onClick={listen} disabled={voice === 'stopping' || (voice === 'idle' && !!pending)} className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-box ${voice !== 'idle' ? 'bg-ink text-field' : 'text-ink2 hover:bg-paper2'}`} aria-label={micLabel} aria-pressed={voice !== 'idle'} title={micLabel}>
                {voice === 'idle' ? <Mic size={18} /> : <Square size={16} fill="currentColor" />}
              </button>
            )}
            <textarea ref={box} readOnly={voice !== 'idle'} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey} rows={1} maxLength={2000}
              placeholder={hint ? tr(`e.g. ${hint}`, `例如：${hint}`) : tr('What do you need?', '说说你要办的事…')}
              autoComplete="off" aria-label={tr('Message', '消息')} className="max-h-32 min-h-[40px] min-w-0 flex-1 resize-none bg-transparent px-1 py-2 text-body outline-none focus-visible:outline-none" />
            <button className="flex h-10 w-10 shrink-0 items-center justify-center rounded-box bg-[var(--action)] text-[var(--action-ink)] disabled:opacity-40" disabled={voice !== 'idle' || (!text.trim() && !attachment) || !!pending} aria-label={tr('Send', '发送')}><SendHorizontal size={18} /></button>
          </div>
        </form>
      </div>
      </div>
      {trail && <RequestModal planId={trail.planId} row={trail} onClose={() => setTrail(null)} />}
    </main>
  )
}
