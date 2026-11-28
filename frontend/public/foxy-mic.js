// The AudioContext resamples the microphone to the model's 16 kHz rate.
class FoxyMic extends AudioWorkletProcessor {
  constructor() {
    super()
    this.frame = new Int16Array(1600)
    this.used = 0
    this.closed = false
    this.port.onmessage = () => {
      this.closed = true
      if (this.used) this.port.postMessage(this.frame.slice(0, this.used).buffer)
      this.port.postMessage('flushed')
    }
  }
  process(inputs) {
    if (this.closed) return false
    for (const value of inputs[0][0] || []) {
      this.frame[this.used++] = Math.round(Math.max(-1, Math.min(1, value)) * (value < 0 ? 32768 : 32767))
      if (this.used === this.frame.length) {
        this.port.postMessage(this.frame.buffer, [this.frame.buffer])
        this.frame = new Int16Array(1600)
        this.used = 0
      }
    }
    return true
  }
}
registerProcessor('foxy-mic', FoxyMic)
