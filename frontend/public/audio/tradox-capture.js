/* Local PCM16 capture. No microphone data leaves until Live voice is enabled. */
class TradoxCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.remaining = this.ratio;
    this.total = 0;
    this.frame = new Int16Array(320);
    this.offset = 0;
    this.energy = 0;
    this.active = true;
    this.port.onmessage = event => { if (event.data === "stop") this.active = false; };
  }
  process(inputs, outputs) {
    for (const channel of outputs[0] || []) channel.fill(0);
    if (!this.active) return false;
    const samples = inputs[0]?.[0];
    if (!samples) return true;
    for (const sample of samples) {
      let weight = 1;
      while (weight > 1e-8) {
        const take = Math.min(weight, this.remaining);
        this.total += sample * take;
        this.remaining -= take;
        weight -= take;
        if (this.remaining < 1e-8) {
          const value = Math.max(-1, Math.min(1, this.total / this.ratio));
          this.frame[this.offset++] = Math.round(value * (value < 0 ? 32768 : 32767));
          this.energy += value * value;
          this.total = 0;
          this.remaining = this.ratio;
          if (this.offset === this.frame.length) {
            this.port.postMessage({ pcm: this.frame.buffer, rms: Math.sqrt(this.energy / this.offset) }, [this.frame.buffer]);
            this.frame = new Int16Array(320);
            this.offset = 0;
            this.energy = 0;
          }
        }
      }
    }
    return true;
  }
}
registerProcessor("tradox-capture", TradoxCapture);
