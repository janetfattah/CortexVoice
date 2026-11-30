/**
 * AudioWorkletProcessor : capture le micro navigateur, rééchantillonne vers 16 kHz Mono
 * et émet des trames PCM 16-bit Little-Endian exactes de 512 échantillons (32 ms = 1024 octets).
 */
class PcmRecorderProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.targetSampleRate = (options.processorOptions && options.processorOptions.targetSampleRate) || 16000;
    this.ratio = sampleRate / this.targetSampleRate;
    this.frameSize = 512;
    this.acc = new Int16Array(this.frameSize);
    this.accIndex = 0;
    this.srcOffset = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || input.length === 0) return true;
    const channelData = input[0];
    if (!channelData || channelData.length === 0) return true;

    while (this.srcOffset < channelData.length) {
      const idx = Math.floor(this.srcOffset);
      const sample = Math.max(-1, Math.min(1, channelData[idx]));
      this.acc[this.accIndex++] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
      this.srcOffset += this.ratio;

      if (this.accIndex >= this.frameSize) {
        const frameCopy = new Int16Array(this.acc);
        this.port.postMessage(frameCopy.buffer, [frameCopy.buffer]);
        this.accIndex = 0;
      }
    }
    this.srcOffset -= channelData.length;
    return true;
  }
}

registerProcessor("pcm-recorder-processor", PcmRecorderProcessor);
