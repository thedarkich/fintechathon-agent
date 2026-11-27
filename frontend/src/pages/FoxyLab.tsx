import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useLang } from '../i18n'
import { SiteFooter, SiteHeader } from '../components/SiteChrome'
import { FoxyMascot, type FoxyIntro, type FoxyVariant } from '../components/FoxyMascot'
import { playSplash, setSplashChoice, splashChoice, type SplashChoice, type SplashMoment } from '../components/FoxySplash'

/** /foxy: every animation of 小狐 side by side, to replay, preview full screen and pick for opening and sign-in. */
export default function FoxyLab() {
  const { tr } = useLang()
  const [boot, setBoot] = useState<SplashChoice>(() => splashChoice('boot'))
  const [welcome, setWelcome] = useState<SplashChoice>(() => splashChoice('welcome'))
  const [runs, setRuns] = useState<Record<string, number>>({})
  useEffect(() => { document.title = tr("Foxy's animations", '小狐的动画') + ' · ' + tr('Central Union Bank', '中联银行') }, [tr])

  const choose = (moment: SplashMoment, choice: SplashChoice) => {
    setSplashChoice(moment, choice)
    if (moment === 'boot') setBoot(choice); else setWelcome(choice)
  }
  const replay = (id: string) => setRuns((r) => ({ ...r, [id]: (r[id] ?? 0) + 1 }))

  const intros: { id: FoxyIntro; name: string; text: string }[] = [
    { id: 'wake', name: tr('Wake up', '苏醒'), text: tr('Asleep with a little Zzz, then both ears spring up and the eyes pop open. A calm way to open the bank.', '先打个盹冒出 Zzz，然后两只耳朵弹起来、眼睛一下睁开。适合打开网站时。') },
    { id: 'peek', name: tr('Peek-a-boo', '探头'), text: tr('Rises out of the disc, glances left and right, ducks, then pops up with a wiggle of the ears.', '从圆盘里慢慢探出头，左看看右看看，一缩，再蹦出来抖抖耳朵。') },
    { id: 'wink', name: tr('Wink hello', '眨眼问好'), text: tr('Drops in with a squash, tilts its head, winks and blushes, and a heart floats up. Made for "welcome back".', '从上面落下来压扁再弹起，歪头眨眼、脸红，飘出一颗小心心。适合登录后的“欢迎回来”。') },
    { id: 'coin', name: tr('Coin catch', '接金币'), text: tr("A ¥ coin falls, bounces off its head with a spin, and Foxy catches it, smiling. The bank's own trick.", '一枚 ¥ 金币掉下来，在头顶转着弹起，小狐稳稳接住，笑眯了眼。最有银行味。') },
  ]
  const loops: { id: FoxyVariant; name: string; text: string }[] = [
    { id: 'orbit', name: tr('Orbit (loading)', '绕尾（加载中）'), text: tr("The ribbon circles the head and Foxy's eyes follow it. Shown while a page loads.", '丝带绕着头转圈，小狐的眼睛跟着转。页面加载时出现。') },
    { id: 'think', name: tr('Thinking', '思考'), text: tr('Tilts its head, looks up and thinks, with dots going in a thought bubble. Shown in the chat while Foxy works on what you asked.', '歪着头往上看、在想事情，思考泡泡里的小点一跳一跳。你问小狐问题、它在处理时出现在对话里。') },
    { id: 'idle', name: tr('Idle', '待机'), text: tr('Breathes, blinks and flicks an ear now and then. Greets you on the assistant page; hover to get a wink.', '轻轻呼吸、眨眼，偶尔抖一下耳朵。在助手页迎接你，鼠标移上去会眨眼。') },
  ]

  return <div className="public-site"><SiteHeader />
    <main className="mx-auto w-full max-w-5xl px-4 pb-16 pt-10" tabIndex={-1}>
      <h1 className="text-3xl font-bold">{tr("Foxy's animations", '小狐的动画')}</h1>
      <p className="mt-2 max-w-2xl text-ink2">{tr('Pick which one plays when the site opens (once per tab) and right after signing in. Your choice is kept in this browser; tap any splash to skip it.',
        '选一个在打开网站时（每个标签页一次）播放，再选一个在登录后播放。选择保存在这个浏览器里；播放时轻点任意处可跳过。')}</p>

      <div className="mt-8 grid gap-5 sm:grid-cols-2">
        {intros.map((v) => (
          <section key={v.id} className="card overflow-hidden !p-0">
            <button type="button" className="fx-lab-stage" onClick={() => replay(v.id)} aria-label={tr(`Replay ${v.name}`, `重播「${v.name}」`)}>
              <FoxyMascot key={runs[v.id] ?? 0} variant={v.id} size={150} />
            </button>
            <div className="p-5">
              <h2 className="text-lg font-semibold">{v.name}</h2>
              <p className="mt-1 text-sm text-ink2">{v.text}</p>
              <div className="mt-4 flex flex-wrap gap-2">
                <button type="button" className="site-button secondary !min-h-9 !px-4 !py-2 !text-sm" onClick={() => replay(v.id)}>{tr('Replay', '再播一次')}</button>
                <button type="button" className="site-button secondary !min-h-9 !px-4 !py-2 !text-sm" onClick={() => playSplash('welcome', { variant: v.id, name: tr('Alex', '小明') })}>{tr('Full screen', '全屏预览')}</button>
              </div>
              <div className="mt-3 flex flex-wrap gap-2 text-sm">
                <Pick on={boot === v.id} onClick={() => choose('boot', v.id)}>{tr('When the site opens', '打开网站时')}</Pick>
                <Pick on={welcome === v.id} onClick={() => choose('welcome', v.id)}>{tr('After sign-in', '登录后')}</Pick>
              </div>
            </div>
          </section>
        ))}
      </div>

      <div className="mt-6 flex flex-wrap items-center gap-2 text-sm text-ink2">
        <span>{tr('Turn off:', '关闭：')}</span>
        <Pick on={boot === 'off'} onClick={() => choose('boot', 'off')}>{tr('no splash when the site opens', '打开网站时不播放')}</Pick>
        <Pick on={welcome === 'off'} onClick={() => choose('welcome', 'off')}>{tr('no splash after sign-in', '登录后不播放')}</Pick>
      </div>

      <h2 className="mt-12 text-xl font-bold">{tr('Always moving', '一直在动的')}</h2>
      <div className="mt-4 grid gap-5 sm:grid-cols-2">
        {loops.map((v) => (
          <section key={v.id} className="card overflow-hidden !p-0">
            <div className="fx-lab-stage"><FoxyMascot variant={v.id} size={150} /></div>
            <div className="p-5"><h3 className="text-lg font-semibold">{v.name}</h3><p className="mt-1 text-sm text-ink2">{v.text}</p></div>
          </section>
        ))}
      </div>

      <p className="mt-10 text-sm"><Link className="underline" to="/">{tr('Back to the bank', '返回首页')}</Link></p>
    </main><SiteFooter />
  </div>
}

function Pick({ on, onClick, children }: { on: boolean; onClick: () => void; children: string }) {
  return <button type="button" aria-pressed={on} onClick={onClick}
    className={`rounded-full border px-3 py-1.5 font-medium transition-colors ${on ? 'border-[var(--action)] bg-[var(--accent-wash)] text-[var(--action)]' : 'border-rule text-ink2 hover:bg-field'}`}>
    {on ? '✓ ' : ''}{children}
  </button>
}
