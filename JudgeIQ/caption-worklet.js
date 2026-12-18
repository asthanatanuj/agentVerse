class PitchCaptions extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = new Int16Array(sampleRate * 4);
    this.length = 0;
    this.peak = 0;
    this.finished = false;
    this.port.onmessage = () => {
      this.finished = true;
      this.flush();
      this.port.postMessage(null);
    };
  }

  flush() {
    if (this.length >= sampleRate / 4 && this.peak >= 0.003) {
      const chunk = this.buffer.slice(0, this.length);
      this.port.postMessage(chunk.buffer, [chunk.buffer]);
    }
    this.length = 0;
    this.peak = 0;
  }

  process(inputs) {
    if (this.finished) return false;
    for (const sample of inputs[0]?.[0] ?? []) {
      this.peak = Math.max(this.peak, Math.abs(sample));
      this.buffer[this.length++] = Math.round(
        Math.max(-1, Math.min(1, sample)) * 32767,
      );
      if (this.length === this.buffer.length) this.flush();
    }
    return true;
  }
}

registerProcessor("pitch-captions", PitchCaptions);
