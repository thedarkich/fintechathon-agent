import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { useLang } from '../i18n'
import { api, errorText } from '../api/client'
import type { Message, Plan, PlanResult } from '../api/types'

type Chat = {
  conversationId: string | null
  messages: Message[]
  escalated: boolean
  pending: string | null
  error: string
  planId: string | null
  setPlanId: (id: string | null) => void
  send: (text: string, attachmentId?: string) => Promise<void>
  apply: (result: PlanResult) => void
  reload: () => Promise<void>
  newConversation: () => Promise<void>
  openConversation: (id: string) => Promise<void>
}
const ChatContext = createContext<Chat | null>(null)

const BANK_QUERIES = ['conversations', 'bills', 'transfers', 'overview', 'transactions', 'report', 'cards', 'subscriptions', 'wealth', 'scheduled', 'notifications', 'audit', 'phone', 'locks', 'plans', 'payees', 'anomalies', 'clock', 'funds', 'gold', 'deposits', 'market', 'fund', 'assistant-limits', 'risk-assessment']

/** One conversation shared by every workspace page, so a button on Controls can ask the assistant and land here. */
export function ChatProvider({ children }: { children: ReactNode }) {
  const { lang } = useLang()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [escalated, setEscalated] = useState(false)
  const [pending, setPending] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [planId, setPlanId] = useState<string | null>(null)
  const starting = useRef<Promise<string> | null>(null)  // a new chat the server is still opening
  const chosenEmpty = useRef(false)  // the customer pressed New chat: an empty chat they asked for stays put
  const shown = useRef(0)  // how many messages are on screen, for the timer below
  // bumped by every change made on this page (a send, a card's result, another chat opened): a look at the bank that
  // began before one is out of date when it comes back, and is dropped instead of wiping the new messages
  const changes = useRef(0)
  const onScreen = useRef<string | null>(null)  // the chat on screen now, for answers that arrive late
  const sending = useRef(false)  // two quick presses of Send send once

  const refreshBank = useCallback(() => {
    for (const key of BANK_QUERIES) void qc.invalidateQueries({ queryKey: [key] })
  }, [qc])

  /** A reply's plan is written in the language the customer typed; the slip follows the interface language. */
  const showPlan = useCallback((plan: Plan, written: string | undefined) => {
    setPlanId(plan.id)
    if (!written || written === lang) qc.setQueryData(['plan', plan.id, lang], plan)
    else void qc.invalidateQueries({ queryKey: ['plan', plan.id, lang] })
  }, [lang, qc])

  const reload = useCallback(async () => {
    const seen = changes.current
    const body = await api.conversation(conversationId)
    if (seen !== changes.current || starting.current || sending.current) return
    onScreen.current = body.conversation_id
    setConversationId(body.conversation_id)
    setMessages(body.messages)
    setEscalated(body.escalated)
    const last = [...body.messages].reverse().find((m) => m.plan_id)
    if (last?.plan_id) setPlanId(last.plan_id)
  }, [conversationId])

  useEffect(() => { void reload().catch(() => undefined) }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // the same chat can go on in the WeChat Mini Program: while this page is visible and nothing is being sent, read it
  // again every few seconds and show what was added there (and the chat list, for a chat started on the phone)
  useEffect(() => { shown.current = messages.length }, [messages])
  useEffect(() => { onScreen.current = conversationId }, [conversationId])
  useEffect(() => {
    if (!conversationId) return
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible' || pending || sending.current || starting.current) return
      const seen = changes.current
      const stale = () => changes.current !== seen || sending.current || onScreen.current !== conversationId
      if (shown.current === 0 && !chosenEmpty.current) {
        // nothing typed here yet and no New chat pressed: a chat that began on the phone since is the one to show
        void api.conversations().then(({ items }) => {
          if (stale()) return
          const latest = items.find(item => item.via !== 'market_alert')
          if (latest && latest.id !== conversationId && shown.current === 0 && !chosenEmpty.current) void openConversation(latest.id)
        }).catch(() => undefined)
        return
      }
      void api.conversation(conversationId).then((body) => {
        if (stale() || body.conversation_id !== conversationId) return
        setMessages((current) => {
          const last = (list: Message[]) => list[list.length - 1]?.id
          if (body.messages.length === current.length && last(body.messages) === last(current)) return current
          void qc.invalidateQueries({ queryKey: ['conversations'] })
          void qc.invalidateQueries({ queryKey: ['plan'] })
          return body.messages
        })
      }).catch(() => undefined)
    }, 6000)
    return () => window.clearInterval(timer)
  }, [conversationId, pending, qc]) // eslint-disable-line react-hooks/exhaustive-deps

  const send = useCallback(async (text: string, attachmentId?: string) => {
    const message = text.trim()
    if (!message || pending || sending.current) return
    sending.current = true
    changes.current += 1
    setPending(message)
    setError('')
    navigate('/assistant')
    try {
      // a message typed straight after "New chat" belongs to the new chat, not the one on screen before it
      const target = starting.current ? await starting.current : onScreen.current
      const body = await api.chat(message, target, lang, attachmentId)
      onScreen.current = body.conversation_id
      setConversationId(body.conversation_id)
      setEscalated(body.escalated)
      setMessages((current) => [...current, ...body.messages])
      // a follow-up can replace or stop an earlier card ('改成300', '算了'): every card on screen re-reads its plan
      void qc.invalidateQueries({ queryKey: ['plan'] })
      if (body.plan) showPlan(body.plan, body.messages[body.messages.length - 1]?.lang)
      refreshBank()
    } catch (err) {
      setError(errorText(err, lang))
    } finally {
      changes.current += 1
      sending.current = false
      setPending(null)
    }
  }, [conversationId, lang, pending, navigate, qc, refreshBank, showPlan])

  const apply = useCallback((result: PlanResult) => {
    changes.current += 1
    if (result.plan.source === 'screen') {
      qc.setQueryData(['plan', result.plan.id, lang], result.plan)
      refreshBank()
      return
    }
    setMessages((current) => [...current, ...result.messages])
    showPlan(result.plan, result.messages[result.messages.length - 1]?.lang)
    refreshBank()
  }, [lang, qc, refreshBank, showPlan])

  const newConversation = useCallback(async () => {
    if (starting.current || sending.current) return
    changes.current += 1
    setError('')
    const started = api.newConversation().then((body) => body.conversation_id)
    starting.current = started
    try {
      const id = await started
      // Only replace the visible conversation after the server has created it.
      chosenEmpty.current = true
      onScreen.current = id
      setConversationId(id)
      setMessages([])
      setEscalated(false)
      setPlanId(null)
    } catch (err) {
      setError(errorText(err, lang))
    } finally {
      if (starting.current === started) starting.current = null
    }
  }, [lang])

  /** A chat from the history list: its messages come back as they were, cards and all. */
  const openConversation = useCallback(async (id: string) => {
    changes.current += 1
    const mine = changes.current
    try {
      const body = await api.conversation(id)
      void qc.invalidateQueries({ queryKey: ['notifications'] })
      if (changes.current !== mine) return  // something else was opened or sent meanwhile
      onScreen.current = body.conversation_id
      setConversationId(body.conversation_id)
      setMessages(body.messages)
      setEscalated(body.escalated)
      setError('')
      setPlanId([...body.messages].reverse().find((m) => m.plan_id)?.plan_id ?? null)
    } catch (err) {
      setError(errorText(err, lang))
    }
  }, [lang, qc])

  return (
    <ChatContext.Provider value={{ conversationId, messages, escalated, pending, error, planId, setPlanId, send, apply, reload, newConversation, openConversation }}>
      {children}
    </ChatContext.Provider>
  )
}

export function useChat() {
  const ctx = useContext(ChatContext)
  if (!ctx) throw new Error('useChat outside ChatProvider')
  return ctx
}
