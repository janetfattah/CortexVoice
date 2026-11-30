import { WS_VOICE_URL } from "./api-client";

export interface VoiceServerEvent {
  type: string;
  [key: string]: unknown;
}

export interface VoiceWsCallbacks {
  onOpen?: () => void;
  onClose?: () => void;
  onEvent: (event: VoiceServerEvent) => void;
  onVolumeLevel?: (rms: number) => void;
}

/**
 * Client WebSocket full-duplex :
 * - Capture micro via AudioWorklet (PCM 16 kHz binaire 32 ms)
 * - Lecture PCM 16 kHz entrante en file Web Audio API sans coupure
 * - Purge audio instantanée (< 30 ms) sur `control.clear_audio` (Barge-in)
 */
export class VoiceWsClient {
  private ws: WebSocket | null = null;
  private captureCtx: AudioContext | null = null;
  private playbackCtx: AudioContext | null = null;
  private mediaStream: MediaStream | null = null;
  private workletNode: AudioWorkletNode | null = null;
  private activeSources: Set<AudioBufferSourceNode> = new Set();
  private nextPlayTime = 0;

  constructor(private readonly callbacks: VoiceWsCallbacks) {}

  async connect(language: "fr" | "en" | "ar", enableMic = true): Promise<void> {
    const url = `${WS_VOICE_URL}?language=${language}&channel=web`;
    const ws = new WebSocket(url);
    ws.binaryType = "arraybuffer";
    this.ws = ws;

    this.playbackCtx = new AudioContext({ sampleRate: 16000 });
    this.nextPlayTime = this.playbackCtx.currentTime;

    ws.onopen = async () => {
      this.callbacks.onOpen?.();
      if (enableMic) {
        await this.startMicCapture();
      }
    };

    ws.onmessage = (evt) => {
      if (evt.data instanceof ArrayBuffer) {
        this.enqueuePcmPlayback(evt.data);
        return;
      }
      try {
        const parsed = JSON.parse(String(evt.data)) as VoiceServerEvent;
        if (parsed.type === "control.clear_audio") {
          this.clearAudioQueue();
        }
        this.callbacks.onEvent(parsed);
      } catch {
        // Ignore invalid JSON
      }
    };

    ws.onclose = () => {
      this.stopMicCapture();
      this.clearAudioQueue();
      this.callbacks.onClose?.();
    };
  }

  private async startMicCapture(): Promise<void> {
    if (!navigator.mediaDevices?.getUserMedia) return;
    try {
      this.mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      });
      this.captureCtx = new AudioContext();
      await this.captureCtx.audioWorklet.addModule("/worklets/pcm-recorder-processor.js");
      const source = this.captureCtx.createMediaStreamSource(this.mediaStream);
      this.workletNode = new AudioWorkletNode(this.captureCtx, "pcm-recorder-processor", {
        processorOptions: { targetSampleRate: 16000 },
      });

      this.workletNode.port.onmessage = (e: MessageEvent<ArrayBuffer>) => {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send(e.data);
        }
        if (this.callbacks.onVolumeLevel) {
          const pcm = new Int16Array(e.data);
          let sumSq = 0;
          for (let i = 0; i < pcm.length; i++) {
            const v = pcm[i] / 32768;
            sumSq += v * v;
          }
          this.callbacks.onVolumeLevel(Math.sqrt(sumSq / Math.max(1, pcm.length)));
        }
      };

      source.connect(this.workletNode);
    } catch {
      // Micro non autorisé : l'utilisateur peut toujours tester via texte
    }
  }

  private enqueuePcmPlayback(pcmBuffer: ArrayBuffer): void {
    if (!this.playbackCtx || pcmBuffer.byteLength < 2) return;
    if (this.playbackCtx.state === "suspended") {
      void this.playbackCtx.resume();
    }
    const int16 = new Int16Array(pcmBuffer);
    const audioBuf = this.playbackCtx.createBuffer(1, int16.length, 16000);
    const channel = audioBuf.getChannelData(0);
    for (let i = 0; i < int16.length; i++) {
      channel[i] = int16[i] / 32768;
    }

    const src = this.playbackCtx.createBufferSource();
    src.buffer = audioBuf;
    src.connect(this.playbackCtx.destination);

    const now = this.playbackCtx.currentTime;
    const startAt = Math.max(now + 0.01, this.nextPlayTime);
    src.start(startAt);
    this.nextPlayTime = startAt + audioBuf.duration;

    this.activeSources.add(src);
    src.onended = () => {
      this.activeSources.delete(src);
    };
  }

  clearAudioQueue(): void {
    for (const src of this.activeSources) {
      try {
        src.stop();
      } catch {
        // Already stopped
      }
    }
    this.activeSources.clear();
    if (this.playbackCtx) {
      this.nextPlayTime = this.playbackCtx.currentTime;
    }
  }

  sendText(text: string): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "text.input", text }));
    }
  }

  sendInterrupt(): void {
    this.clearAudioQueue();
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "control.interrupt" }));
    }
  }

  updateLanguage(language: "fr" | "en" | "ar"): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "session.config", language }));
    }
  }

  private stopMicCapture(): void {
    this.workletNode?.disconnect();
    this.workletNode = null;
    this.mediaStream?.getTracks().forEach((t) => t.stop());
    this.mediaStream = null;
    if (this.captureCtx) {
      void this.captureCtx.close();
      this.captureCtx = null;
    }
  }

  disconnect(): void {
    this.stopMicCapture();
    this.clearAudioQueue();
    if (this.playbackCtx) {
      void this.playbackCtx.close();
      this.playbackCtx = null;
    }
    if (this.ws) {
      this.ws.close(1000, "User hangup");
      this.ws = null;
    }
  }
}
