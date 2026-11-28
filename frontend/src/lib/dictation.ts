type Phase = 'connecting' | 'listening' | 'finishing'
type Callbacks = {
  phase: (phase: Phase) => void
  transcript: (value: string) => void
  end: (issue?: 'microphone' | 'service' | 'empty') => void
}

export function dictate(callback: Callbacks) {
  let closed = false
  let finishing = false
  let stream: MediaStream | undefined
  let context: AudioContext | undefined
  let socket: WebSocket | undefined
  let capture: AudioWorkletNode | undefined
  let timer: ReturnType<typeof setTimeout>
  let confirmed = ''
  let heard = false

  function releaseMic() {
    stream?.getTracks().forEach(track => track.stop())
    capture?.disconnect()
    if (context && context.state !== 'closed') void context.close().catch(() => {})
    context = undefined
  }
  function close(issue?: 'microphone' | 'service' | 'empty', notify = true) {
    if (closed) return
    closed = true
    clearTimeout(timer)
    releaseMic()
    socket?.close()
    if (notify) callback.end(issue)
  }
  function stop() {
    if (finishing || closed) return
    if (!capture) { close(); return }
    finishing = true
    callback.phase('finishing')
    capture.port.postMessage('stop')
    clearTimeout(timer)
    timer = setTimeout(() => close('service'), 10000)
  }

  async function start() {
    callback.phase('connecting')
    context = new AudioContext({ sampleRate: 16000 })
    await context.resume()
    if (closed) return
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true } })
    if (closed) { releaseMic(); return }
    await context.audioWorklet.addModule('/foxy-mic.js')
    if (closed) return
    const source = context.createMediaStreamSource(stream)
    const ws = new WebSocket(new URL('/api/speech', location.origin.replace(/^http/, 'ws')))
    socket = ws
    timer = setTimeout(() => close('service'), 18000)
    ws.onmessage = event => {
      if (closed) return
      try {
        const msg = JSON.parse(event.data)
        if (msg.event === 'ready' && context) {
          capture = new AudioWorkletNode(context, 'foxy-mic')
          capture.port.onmessage = ({ data }) => {
            if (closed || ws.readyState !== WebSocket.OPEN) return
            if (data === 'flushed') {
              ws.send('stop')
              releaseMic()
            } else if (ws.bufferedAmount < 64000) ws.send(data)
            else close('service')
          }
          source.connect(capture)
          capture.connect(context.destination) // output stays silent
          callback.phase('listening')
          clearTimeout(timer)
          timer = setTimeout(stop, 59000)
        } else if (msg.event === 'text') {
          const words = String(msg.text).trim()
          const joined = confirmed && /[a-z0-9.!?]$/i.test(confirmed) && /^[a-z0-9]/i.test(words)
            ? confirmed + ' ' + words : confirmed + words
          if (msg.final) confirmed = joined
          if (words) heard = true
          callback.transcript(joined)
        } else if (msg.event === 'done') close(heard ? undefined : 'empty')
        else if (msg.event === 'error') close('service')
      } catch { close('service') }
    }
    ws.onerror = ws.onclose = () => close('service')
  }
  void start().catch(() => close('microphone'))
  return { stop, cancel: () => close(undefined, false) }
}
