import { useCallback, useEffect, useRef, useState } from 'react'
import { useLang } from '../i18n'
import { FOXY_INTROS, FoxyMascot, INTRO_MS, type FoxyIntro } from './FoxyMascot'

/**
 * The full-screen moment with 小狐 / Foxy: when the site opens (once per tab) and right after signing in.
 * Which animation plays is chosen on the /foxy page and kept in this browser; tapping skips it.
 */
export type SplashMoment = 'boot' | 'welcome'
export type SplashChoice = FoxyIntro | 'off'

const DEFAULTS: Record<SplashMoment, SplashChoice> = { boot: 'wake', welcome: 'wink' }
const KEY: Record<SplashMoment, string> = { boot: 'foxy_boot', welcome: 'foxy_welcome' }
const SEEN = 'foxy_seen'
const EVENT = 'foxy:splash'
const LEAVE_MS = 420

export function splashChoice(moment: SplashMoment): SplashChoice {
  try {
    const saved = localStorage.getItem(KEY[moment])
    if (saved === 'off' || (FOXY_INTROS as readonly string[]).includes(saved ?? '')) return saved as SplashChoice
  } catch { /* storage blocked */ }
  return DEFAULTS[moment]
}

export function setSplashChoice(moment: SplashMoment, choice: SplashChoice) {
  try { localStorage.setItem(KEY[moment], choice) } catch { /* storage blocked */ }
}

type Show = { moment: SplashMoment; variant: FoxyIntro; name?: string; key: number }

/** Ask the host to play the splash now: after sign-in, or a preview from the /foxy page (`variant` forces one). */
export function playSplash(moment: SplashMoment, options: { name?: string; variant?: FoxyIntro } = {}) {
  window.dispatchEvent(new CustomEvent(EVENT, { detail: { moment, ...options } }))
}

const reducedMotion = () => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches

/** Mounted once in App: plays the opening splash on a tab's first load and listens for later ones. */
export function FoxySplashHost() {
  const [show, setShow] = useState<Show | null>(null)
  const counter = useRef(0)

  const start = useCallback((moment: SplashMoment, name?: string, forced?: FoxyIntro) => {
    const choice = forced ?? splashChoice(moment)
    // automated browsers (the e2e tests) get no splash, so it never covers what they click; a preview still plays
    if (choice === 'off' || (navigator.webdriver && !forced)) return
    setShow({ moment, variant: choice, name, key: ++counter.current })
  }, [])

  useEffect(() => {
    let seen = false
    try { seen = sessionStorage.getItem(SEEN) === '1'; sessionStorage.setItem(SEEN, '1') } catch { /* storage blocked */ }
    // a page opened by a link inside the app's own flows (e.g. ?next=) still gets it once per tab
    if (!seen) start('boot')
    const listen = (event: Event) => {
      const detail = (event as CustomEvent<{ moment: SplashMoment; name?: string; variant?: FoxyIntro }>).detail
      start(detail.moment, detail.name, detail.variant)
    }
    window.addEventListener(EVENT, listen)
    return () => window.removeEventListener(EVENT, listen)
  }, [start])

  if (!show) return null
  return <FoxySplash {...show} key={show.key} onDone={() => setShow(null)} />
}

function FoxySplash({ moment, variant, name, onDone }: Show & { onDone: () => void }) {
  const { tr } = useLang()
  const [leaving, setLeaving] = useState(false)
  const still = reducedMotion()
  const total = still ? 900 : INTRO_MS[variant] + 250

  const leave = useCallback(() => setLeaving(true), [])
  useEffect(() => {
    const timer = window.setTimeout(leave, total)
    return () => window.clearTimeout(timer)
  }, [leave, total])
  useEffect(() => {
    if (!leaving) return
    const timer = window.setTimeout(onDone, still ? 0 : LEAVE_MS)
    return () => window.clearTimeout(timer)
  }, [leaving, onDone, still])
  useEffect(() => {
    const key = (event: KeyboardEvent) => { if (event.key === 'Escape' || event.key === 'Enter' || event.key === ' ') leave() }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [leave])

  const who = name?.trim()
  const title = moment === 'welcome'
    ? (who ? tr(`Hi, ${who}!`, `${who}，欢迎回来！`) : tr('Welcome back!', '欢迎回来！'))
    : tr('Central Union Bank', '中联银行')
  const line = moment === 'welcome'
    ? tr('Foxy has everything ready for you.', '小狐已经帮你准备好了。')
    : {
        wake: tr('Foxy is waking up…', '小狐醒来啦…'),
        peek: tr('Foxy is peeking in…', '小狐探出头来…'),
        wink: tr('Foxy says hello…', '小狐来打招呼…'),
        coin: tr('Foxy is minding your money…', '小狐帮你看好每一分钱…'),
      }[variant]

  return (
    <div className={`fx-splash${leaving ? ' is-leaving' : ''}`} role="status" aria-live="polite" onClick={leave}
      style={{ ['--fx-total' as string]: `${total}ms` }}>
      <div className="fx-splash-glow" aria-hidden />
      <div className="fx-splash-bits" aria-hidden>{BITS.map((b, i) => <i key={i} style={b} />)}</div>
      <div className="fx-splash-stage">
        <div className="fx-splash-halo" aria-hidden />
        <FoxyMascot variant={still ? 'still' : variant} size={176} label={tr('Foxy, the bank assistant', '小狐，银行助手')} />
      </div>
      <p className="fx-splash-title">{title}</p>
      <p className="fx-splash-line">{line}</p>
      <div className="fx-splash-bar" aria-hidden><span /></div>
      <p className="fx-splash-skip">{tr('Tap anywhere to skip', '轻点任意处跳过')}</p>
    </div>
  )
}

/** Small lights drifting up behind Foxy: fixed positions so every visit looks the same. */
const BITS = [
  [8, 3.6, 0, 6], [18, 4.4, 1.1, 4], [27, 3.2, .4, 7], [36, 5, 2, 5], [47, 3.8, .8, 4], [56, 4.6, 1.6, 6],
  [64, 3.4, .2, 5], [73, 4.2, 1.3, 7], [82, 3.6, .6, 4], [91, 4.8, 1.9, 6], [13, 5.2, 2.4, 3], [69, 5.4, 2.8, 3],
].map(([left, duration, delay, px]) => ({
  left: `${left}%`, width: px, height: px, animationDuration: `${duration}s`, animationDelay: `${delay}s`,
}))
