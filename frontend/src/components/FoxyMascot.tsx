import { useEffect, useId, useState, type CSSProperties } from 'react'
import { useLang } from '../i18n'
import '../foxy.css'

/**
 * 小狐 / Foxy drawn in layers (ears, head, ribbons, face, eyes), so each part can move on its own.
 * The art is traced from the fox logo (1024 px original), so it matches it shape for shape; `variant` picks the animation (foxy.css). Under reduced motion every part stays still.
 */
export type FoxyVariant = 'still' | 'wake' | 'peek' | 'wink' | 'coin' | 'orbit' | 'idle' | 'think'

/** One-shot animations and how long each runs (ms), for the splash to know when to leave. */
export const FOXY_INTROS = ['wake', 'peek', 'wink', 'coin'] as const
export type FoxyIntro = (typeof FOXY_INTROS)[number]
export const INTRO_MS: Record<FoxyIntro, number> = { wake: 2400, peek: 2800, wink: 2400, coin: 2800 }

const DARK = '#1b7c73'
const LIGHT = '#79ccc4'
const FACE = '#e1f3f3'
const DEEP = '#166e65'

export function FoxyMascot({ variant = 'still', size = 160, disc = true, label, className = '', style }: {
  variant?: FoxyVariant; size?: number; disc?: boolean; label?: string; className?: string; style?: CSSProperties
}) {
  const clip = 'fx-clip' + useId().replace(/:/g, '')
  return (
    <svg viewBox="0 0 200 200" width={size} height={size} role={label ? 'img' : undefined} aria-label={label} aria-hidden={label ? undefined : true}
      className={`fx fx--${variant} ${className}`} style={style} overflow="visible">
      <defs><clipPath id={clip}><circle cx="100" cy="100" r="100" /></clipPath></defs>
      {disc && <circle className="fx-disc" cx="100" cy="100" r="100" fill="#fff" />}

      {/* the loading ribbon that circles the head */}
      <g className="fx-orbit">
        <circle cx="100" cy="102" r="92" fill="none" stroke="#3fa99c" strokeWidth="7" strokeLinecap="round" strokeDasharray="120 460" />
        {/* the ribbon's leading end: 120 units of stroke clockwise from 3 o'clock is 74.7° round */}
        <circle cx="124.3" cy="190.7" r="5.5" fill={DARK} />
      </g>

      <g clipPath={variant === 'peek' ? `url(#${clip})` : undefined}>
        <g className="fx-body">
          <g className="fx-earL">
            <path fill={DARK} d="M33.7 23.0 32.9 23.5 31.6 27.0 27.6 40.7 25.4 53.0 25.2 66.9 26.8 77.4 28.9 84.1 31.0 88.6 36.9 97.4 36.9 98.8 33.5 102.8 30.5 108.2 87.5 61.0 81.7 56.2 67.7 43.4 56.5 34.8 48.2 29.7Z" />
            <path fill={DEEP} d="M33.5 24.3 36.4 34.5 36.9 40.9 39.3 42.5 40.1 42.3 41.0 42.8 41.8 45.0 53.5 57.5 59.7 66.1 61.6 69.6 62.6 69.6 70.1 63.2 58.4 51.4 44.7 36.4 34.8 24.6 34.0 24.1Z" />
            <path fill="#fff" d="M38.0 43.1 37.7 46.3 39.1 57.5 42.0 67.2 45.2 72.5 50.3 77.6 58.4 81.4 59.7 81.4 65.6 78.4 65.9 76.8 53.3 58.3 47.1 51.1 39.1 43.1Z" />
          </g>
          <g className="fx-earR">
            <path fill={DARK} d="M166.3 23.0 156.1 27.6 143.2 35.1 131.5 44.2 112.7 61.0 169.5 107.9 165.7 100.9 163.6 98.3 163.6 96.9 168.4 89.7 172.4 80.6 174.6 70.7 174.8 56.7 172.2 39.3 167.4 23.8Z" />
            <path fill="#fff" d="M162.0 43.6 161.2 43.4 159.6 44.4 151.3 53.0 146.2 59.2 134.9 76.3 135.2 77.1 141.9 80.0 147.3 83.3 148.3 82.7 155.6 72.0 159.9 62.1 162.0 49.5Z" />
          </g>
          <path fill={DARK} d="M80.3 55.1 61.6 70.7 66.1 76.8 66.1 78.2 59.7 81.6 56.8 81.1 51.7 78.7 34.0 93.4 36.9 97.4 36.9 98.8 34.8 100.9 31.6 105.7 28.6 112.2 27.6 116.2 26.8 122.4 27.3 127.4 28.4 131.5 30.0 134.7 32.4 137.9 37.5 142.7 45.8 147.3 51.1 148.9 68.8 152.1 77.1 156.1 80.3 158.5 84.1 162.3 95.0 177.5 97.7 180.2 100.7 181.0 102.0 180.5 105.8 176.7 111.9 167.3 116.2 162.0 122.9 156.1 129.6 152.6 137.1 150.7 147.5 149.1 154.8 147.0 162.0 143.2 164.7 141.1 168.7 136.8 171.6 131.5 173.2 124.0 172.7 117.3 171.6 113.0 169.5 107.6 165.7 100.9 163.6 98.3 163.6 96.9 166.0 93.2 150.5 80.3 148.6 82.7 147.3 83.5 141.9 80.3 135.2 77.4 134.7 76.3 138.4 70.4 120.0 55.1 109.8 62.9 100.9 67.2 98.8 66.9 91.3 63.4 86.5 60.2Z" />
          <path fill={DEEP} d="M92.6 164.7 91.8 169.5 92.1 172.7 94.2 174.8 95.6 177.5 97.7 178.6 98.0 179.9 99.1 180.5 101.5 180.2 101.7 178.3 102.5 177.8 104.2 177.8 105.2 176.4 105.5 174.8 107.9 172.7 107.4 166.3 105.2 164.4 100.4 163.3 95.0 163.9ZM131.5 119.9 130.7 119.4 128.8 119.4 125.3 120.5 124.2 121.8 122.4 121.3 117.8 122.6 116.7 124.0 114.3 135.7 115.1 136.3 118.9 133.1 119.1 131.5 117.8 130.4 118.1 129.6 119.7 129.3 121.0 130.1 122.1 129.9 126.1 126.1 125.8 124.2 127.2 123.4 128.8 123.4 131.2 121.0ZM67.7 119.9 67.7 120.7 70.4 123.4 71.7 124.0 76.3 129.3 77.9 130.4 79.2 130.1 80.6 130.9 80.3 133.1 83.3 135.7 84.3 135.2 84.6 133.1 83.8 129.9 81.4 128.8 81.7 126.6 82.5 125.8 82.5 123.7 81.7 122.6 68.8 119.1ZM70.9 86.2 68.8 86.2 65.1 84.1 60.5 83.0 55.4 85.9 49.8 91.8 45.8 98.3 44.2 102.5 43.4 106.6 43.4 111.6 43.9 114.9 46.6 121.5 47.9 121.5 48.2 118.9 50.1 114.6 54.9 109.2 61.6 104.7 70.9 99.6 75.2 96.1 76.6 94.0 76.8 92.1 75.5 90.8 75.0 88.9ZM62.1 70.1 67.5 78.2 72.8 83.0 77.6 85.7 87.8 88.6 114.1 92.6 128.5 97.2 139.0 103.3 145.4 109.0 146.2 110.8 147.3 110.8 144.9 104.9 140.6 99.1 135.2 94.2 128.5 90.5 107.1 83.3 87.3 75.8 80.6 72.0 70.4 63.4Z" />
          <path className="fx-ribbon" fill={LIGHT} d="M50.9 88.1 43.4 92.9 36.9 98.0 32.9 103.1 31.0 106.3 31.0 111.4 33.2 117.3 35.1 119.9 39.3 124.2 46.6 129.3 54.9 133.6 55.9 133.1 55.9 132.0 51.9 128.2 50.3 125.6 48.7 124.5 45.2 118.3 43.9 114.1 43.4 109.8 43.9 104.4 45.8 98.8 48.2 94.5 51.9 89.7 51.9 88.6ZM109.5 70.4 109.5 71.5 119.7 75.8 127.2 80.0 131.2 83.0 139.5 90.8 144.9 98.3 147.5 103.9 149.7 112.4 149.7 116.7 148.9 117.3 148.9 121.8 146.7 127.2 143.8 131.2 143.8 132.3 144.9 132.8 152.1 127.7 158.0 121.8 162.5 115.9 164.7 111.9 165.7 108.4 166.0 100.9 163.6 97.2 156.1 89.9 148.6 84.1 144.3 81.4 133.6 76.3 132.8 76.6 123.7 73.3 110.6 69.9Z" />
          <path fill={FACE} d="M66.7 77.4 59.7 81.1 59.7 82.5 66.7 84.6 72.8 87.3 76.0 90.2 76.8 92.4 75.2 95.8 72.3 98.5 58.4 106.6 54.3 109.5 51.4 112.4 49.5 115.1 48.2 118.6 48.2 122.9 49.0 125.3 51.1 128.8 57.0 134.1 72.8 141.6 82.5 148.1 86.2 152.1 89.7 158.0 91.3 164.1 92.9 164.7 96.7 163.6 103.1 163.6 107.4 164.7 108.7 163.9 109.8 159.3 111.6 155.3 117.3 148.3 125.3 142.7 140.6 135.2 145.1 131.2 147.5 127.7 149.7 122.4 149.9 118.1 149.1 115.4 146.2 110.3 141.6 105.5 136.3 101.5 129.3 97.7 121.0 94.5 113.0 92.4 90.8 89.1 80.6 86.7 76.6 85.1 72.3 82.5 67.7 77.9Z" />
          <g className="fx-blush" fill="#f59a9a">
            <ellipse cx="69" cy="143" rx="8" ry="4.5" /><ellipse cx="131" cy="143" rx="8" ry="4.5" />
          </g>
          <g className="fx-eyes">
            <path className="fx-eye fx-eyeL" fill={DARK} d="M66.1 118.6 66.1 119.4 82.7 135.7 84.1 136.5 84.9 136.3 85.1 134.7 82.7 123.7 81.9 122.6 67.5 118.3Z" />
            <path className="fx-eye fx-eyeR" fill={DARK} d="M133.1 118.6 131.7 118.3 117.5 122.6 116.5 124.2 114.1 134.9 114.3 136.3 115.1 136.5 117.5 134.7 133.1 119.4Z" />
            <g fill="none" stroke={DARK} strokeWidth="4" strokeLinecap="round">
              <path className="fx-lid" d="M66 126Q76 134 86 126" /><path className="fx-lid" d="M134 126Q124 134 114 126" />
              <path className="fx-happy fx-happyL" d="M66 131Q76 118 86 131" /><path className="fx-happy fx-happyR" d="M134 131Q124 118 114 131" />
            </g>
          </g>
        </g>
      </g>

      {/* props that come and go */}
      <g className="fx-bubble">
        <circle className="fx-puff fx-puff-1" cx="176" cy="58" r="4.5" fill="#fff" stroke={DARK} strokeWidth="2.5" />
        <circle className="fx-puff fx-puff-2" cx="188" cy="42" r="6.5" fill="#fff" stroke={DARK} strokeWidth="2.5" />
        <g transform="translate(-92 -16) scale(1.5)">
        <path className="fx-cloud" fill="#fff" stroke={DARK} strokeWidth="2.8" strokeLinejoin="round"
          d="M180 30c-8 0-12-8-7-14 2-3 6-4 9-3 2-6 9-9 15-7 4-5 13-5 17 1 6-1 11 4 10 10 5 3 4 11-2 13-2 6-10 8-15 4-5 5-14 4-17-1-4 2-8 0-10-3Z" />
        <g fill={DARK}>
          <circle className="fx-dot" cx="187" cy="22" r="3.8" />
          <circle className="fx-dot" cx="198" cy="22" r="3.8" />
          <circle className="fx-dot" cx="209" cy="22" r="3.8" />
        </g>
        </g>
      </g>
      <g className="fx-zzz" fill={LIGHT} fontFamily="system-ui, sans-serif" fontWeight="800">
        <text className="fx-z" x="170" y="56" fontSize="16">z</text>
        <text className="fx-z" x="181" y="41" fontSize="20">z</text>
        <text className="fx-z" x="193" y="24" fontSize="25">Z</text>
      </g>
      <g className="fx-heart"><path fill="#f06e7a" d="M178 44c-4-7-15-5-15 3 0 7 9 12 15 17 6-5 15-10 15-17 0-8-11-10-15-3Z" /></g>
      <g className="fx-coin">
        <g className="fx-coin-spin">
          <circle cx="100" cy="44" r="15" fill="#f4b740" stroke="#d89a1c" strokeWidth="3" />
          <text x="100" y="50.5" textAnchor="middle" fontSize="17" fontWeight="800" fill="#8a5a00" fontFamily="system-ui, sans-serif">¥</text>
        </g>
      </g>
      <g fill="#f4c35a">
        <path className="fx-spark fx-spark-1" d="M30 14l3 8 8 3-8 3-3 8-3-8-8-3 8-3Z" />
        <path className="fx-spark fx-spark-2" d="M176 52l2.4 6 6 2.4-6 2.4-2.4 6-2.4-6-6-2.4 6-2.4Z" />
        <path className="fx-spark fx-spark-3" d="M20 150l2 5 5 2-5 2-2 5-2-5-5-2 5-2Z" />
      </g>
    </svg>
  )
}

/**
 * 小狐 thinking, beside the conversation while the assistant works on a request: the fox ponders with a thought bubble,
 * and the line under it moves on as the wait gets longer. The words stay general on purpose: every request is read,
 * then checked by the bank's rules, but this component doesn't know which step is running.
 */
export function FoxyThinking() {
  const { tr } = useLang()
  const [step, setStep] = useState(0)
  useEffect(() => {
    const timers = [1400, 3200, 6000].map((ms, i) => window.setTimeout(() => setStep(i + 1), ms))
    return () => timers.forEach((t) => window.clearTimeout(t))
  }, [])
  const lines = [
    tr('Foxy is thinking…', '小狐正在想…'),
    tr('Working out what you need…', '正在理解你的意思…'),
    tr("Checking it against the bank's rules…", '正在按银行规则核对…'),
    tr('Almost there…', '马上就好…'),
  ]
  return (
    <div className="msg-in fx-thinking" role="status">
      <FoxyMascot variant="think" size={56} />
      <span className="sr-only">{tr('Working on it…', '正在处理…')}</span>
      <span className="fx-thinking-line" aria-hidden key={step}>{lines[step]}</span>
    </div>
  )
}
