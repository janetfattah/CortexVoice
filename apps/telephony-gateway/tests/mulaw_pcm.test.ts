import { describe, expect, it } from "vitest";
import { buildTwilioClearPayload } from "../src/adapters/twilio_stream.js";
import {
  decodeMulawBuffer,
  encodeMulawBuffer,
  mulaw8kToPcm16k,
  pcm16kToMulaw8k,
} from "../src/codecs/mulaw_pcm.js";

describe("ITU-T G.711 µ-law 8 kHz ↔ PCM 16 kHz Codec", () => {
  it("conserves accurate signal-to-noise ratio (> 28 dB) on 440 Hz sine wave", () => {
    const numSamples = 160; // 20 ms @ 8 kHz
    const original = new Int16Array(numSamples);
    for (let i = 0; i < numSamples; i++) {
      original[i] = Math.round(12000 * Math.sin((2 * Math.PI * 440 * i) / 8000));
    }

    const encoded = encodeMulawBuffer(original);
    expect(encoded.length).toBe(160);

    const decoded = decodeMulawBuffer(encoded);
    expect(decoded.length).toBe(160);

    let signalPower = 0;
    let noisePower = 0;
    for (let i = 0; i < numSamples; i++) {
      const err = original[i] - decoded[i];
      signalPower += original[i] * original[i];
      noisePower += err * err;
    }
    const snrDb = 10 * Math.log10(signalPower / Math.max(noisePower, 1));
    expect(snrDb).toBeGreaterThan(28);
  });

  it("preserves exact packet frame sizes across 8 kHz ↔ 16 kHz resampling", () => {
    const mulaw20ms = Buffer.alloc(160, 0xff); // 20 ms silence µ-law 8 kHz
    const pcm16k = mulaw8kToPcm16k(mulaw20ms);
    // 160 samples @ 8 kHz -> 320 samples @ 16 kHz -> 640 bytes s16le
    expect(pcm16k.length).toBe(640);

    const backToMulaw = pcm16kToMulaw8k(pcm16k);
    expect(backToMulaw.length).toBe(160);
  });

  it("builds valid Twilio clear payload for barge-in", () => {
    const payload = JSON.parse(buildTwilioClearPayload("MZ123456"));
    expect(payload).toEqual({ event: "clear", streamSid: "MZ123456" });
  });
});
