/**
 * Transcodeur téléphonique temps réel ITU-T G.711 µ-law (8 kHz, 8-bit) ↔ PCM linéaire (16 kHz, 16-bit s16le).
 * Inclut un filtre passe-bas FIR 3-taps [0.25, 0.5, 0.25] anti-repliement (Shannon-Nyquist < 4 kHz)
 * lors de la décimation 16 kHz → 8 kHz.
 */

const MULAW_BIAS = 0x84;
const MULAW_CLIP = 32635;

// Table de décodage précalculée O(1) pour les 256 symboles G.711 µ-law
const MULAW_DECODE_TABLE = new Int16Array(256);
for (let i = 0; i < 256; i++) {
  const mu = ~i & 0xff;
  const sign = mu & 0x80;
  const exponent = (mu >> 4) & 0x07;
  const mantissa = mu & 0x0f;
  let sample = ((mantissa << 3) + MULAW_BIAS) << exponent;
  sample -= MULAW_BIAS;
  MULAW_DECODE_TABLE[i] = sign !== 0 ? -sample : sample;
}

export function mulawByteToPcm16(byte: number): number {
  return MULAW_DECODE_TABLE[byte & 0xff];
}

export function pcm16ToMulawByte(sample: number): number {
  let sign = 0;
  let pcm = sample;
  if (pcm < 0) {
    sign = 0x80;
    pcm = -pcm;
  }
  if (pcm > MULAW_CLIP) {
    pcm = MULAW_CLIP;
  }
  pcm += MULAW_BIAS;

  let exponent = 7;
  for (let expMask = 0x4000; (pcm & expMask) === 0 && exponent > 0; expMask >>= 1) {
    exponent--;
  }
  const mantissa = (pcm >> (exponent + 3)) & 0x0f;
  return ~(sign | (exponent << 4) | mantissa) & 0xff;
}

/** Décompresse G.711 µ-law 8 kHz (1 octet/sample) vers PCM 16-bit 8 kHz (Int16Array). */
export function decodeMulawBuffer(mulaw: Buffer): Int16Array {
  const pcm8k = new Int16Array(mulaw.length);
  for (let i = 0; i < mulaw.length; i++) {
    pcm8k[i] = MULAW_DECODE_TABLE[mulaw[i]];
  }
  return pcm8k;
}

/** Compresse PCM 16-bit 8 kHz (Int16Array) vers G.711 µ-law 8 kHz (Buffer). */
export function encodeMulawBuffer(pcm8k: Int16Array): Buffer {
  const out = Buffer.allocUnsafe(pcm8k.length);
  for (let i = 0; i < pcm8k.length; i++) {
    out[i] = pcm16ToMulawByte(pcm8k[i]);
  }
  return out;
}

/** Sur-échantillonnage linéaire 8 kHz → 16 kHz (facteur 2). */
export function upsample8kTo16k(pcm8k: Int16Array): Int16Array {
  const len = pcm8k.length;
  const pcm16k = new Int16Array(len * 2);
  for (let i = 0; i < len; i++) {
    const cur = pcm8k[i];
    const next = i + 1 < len ? pcm8k[i + 1] : cur;
    pcm16k[i * 2] = cur;
    pcm16k[i * 2 + 1] = Math.round((cur + next) / 2);
  }
  return pcm16k;
}

/** Filtre passe-bas anti-repliement [0.25, 0.5, 0.25] + décimation 16 kHz → 8 kHz. */
export function downsample16kTo8k(pcm16k: Int16Array): Int16Array {
  const outLen = Math.floor(pcm16k.length / 2);
  const pcm8k = new Int16Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const center = i * 2;
    const prev = center > 0 ? pcm16k[center - 1] : pcm16k[center];
    const curr = pcm16k[center];
    const next = center + 1 < pcm16k.length ? pcm16k[center + 1] : curr;
    pcm8k[i] = Math.round(0.25 * prev + 0.5 * curr + 0.25 * next);
  }
  return pcm8k;
}

/** Pipeline complet entrant : G.711 µ-law 8 kHz → PCM s16le 16 kHz (Buffer). */
export function mulaw8kToPcm16k(mulawBuf: Buffer): Buffer {
  const pcm8k = decodeMulawBuffer(mulawBuf);
  const pcm16k = upsample8kTo16k(pcm8k);
  return Buffer.from(pcm16k.buffer, pcm16k.byteOffset, pcm16k.byteLength);
}

/** Pipeline complet sortant : PCM s16le 16 kHz (Buffer) → G.711 µ-law 8 kHz (Buffer). */
export function pcm16kToMulaw8k(pcm16kBuf: Buffer): Buffer {
  const sampleCount = Math.floor(pcm16kBuf.length / 2);
  const pcm16k = new Int16Array(sampleCount);
  for (let i = 0; i < sampleCount; i++) {
    pcm16k[i] = pcm16kBuf.readInt16LE(i * 2);
  }
  const pcm8k = downsample16kTo8k(pcm16k);
  return encodeMulawBuffer(pcm8k);
}
