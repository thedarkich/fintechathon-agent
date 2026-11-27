import { Component, type ErrorInfo, type ReactNode } from 'react'

type Props = {
  children: ReactNode
  /** when this changes (another page, another stock), a part that failed is drawn again */
  resetKey?: string
  zh?: boolean
  /** a whole page (the header and the tab bar stay) or one part of a page */
  scope?: 'page' | 'part'
}
type State = { error: Error | null }

/**
 * A part of the app that throws while drawing shows a short note with a retry instead of taking the whole app down:
 * without this, one bad value in a chart unmounted everything and left a blank white page.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('A part of the page failed to draw', error, info.componentStack)
  }

  componentDidUpdate(previous: Props) {
    if (this.state.error && previous.resetKey !== this.props.resetKey) this.setState({ error: null })
  }

  render() {
    if (!this.state.error) return this.props.children
    const zh = this.props.zh ?? true
    const page = this.props.scope === 'page'
    return (
      <div role="alert" className={`card ${page ? 'mx-auto mt-10 max-w-md p-6' : 'p-4'} text-center`}>
        <p className="font-semibold">{page ? (zh ? '这一页出了点问题' : 'Something went wrong on this page') : (zh ? '这部分出了点问题' : 'This part failed to load')}</p>
        <p className="mt-1 text-sm text-ink2">{zh ? '其他功能不受影响，你的资金和数据都没有变化。' : 'Nothing else is affected, and your money and data are unchanged.'}</p>
        <button type="button" className="btn btn-ink mt-4 px-5" onClick={() => this.setState({ error: null })}>{zh ? '重试' : 'Try again'}</button>
      </div>
    )
  }
}
