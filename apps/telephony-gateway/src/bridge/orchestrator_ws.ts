import WebSocket from "ws";

export interface OrchestratorBridgeHandlers {
  onPcm16kOut: (pcm16k: Buffer) => void;
  onClearAudio: (reason: string) => void;
  onControlEvent?: (event: Record<string, unknown>) => void;
  onClose?: () => void;
}

const FRAME_BYTES_32MS = 1024; // 512 samples * 2 bytes @ 16 kHz

/**
 * Pont WebSocket binaire vers `ai-orchestrator` (/ws/voice).
 * Agrège l'audio entrant en trames exactes de 32 ms (1024 octets) pour Silero VAD.
 */
export class OrchestratorBridge {
  private ws: WebSocket | null = null;
  private inboundBuffer: Buffer = Buffer.alloc(0);

  constructor(
    private readonly baseWsUrl: string,
    private readonly channel: "twilio" | "acs" | "simulator",
    private readonly language: string,
    private readonly handlers: OrchestratorBridgeHandlers,
  ) {}

  connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      const url = `${this.baseWsUrl}?channel=${encodeURIComponent(this.channel)}&language=${encodeURIComponent(this.language)}`;
      const ws = new WebSocket(url);
      this.ws = ws;

      ws.once("open", () => resolve());
      ws.once("error", (err) => reject(err));

      ws.on("message", (data, isBinary) => {
        if (isBinary) {
          const buf = Buffer.isBuffer(data) ? data : Buffer.from(data as ArrayBuffer);
          this.handlers.onPcm16kOut(buf);
          return;
        }
        try {
          const ev = JSON.parse(data.toString("utf-8")) as Record<string, unknown>;
          if (ev.type === "control.clear_audio") {
            this.handlers.onClearAudio(String(ev.reason ?? "barge_in"));
          }
          this.handlers.onControlEvent?.(ev);
        } catch {
          // Ignore malformed JSON frames
        }
      });

      ws.on("close", () => {
        this.handlers.onClose?.();
      });
    });
  }

  sendPcm16k(chunk: Buffer): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.inboundBuffer = Buffer.concat([this.inboundBuffer, chunk]);
    while (this.inboundBuffer.length >= FRAME_BYTES_32MS) {
      const frame = this.inboundBuffer.subarray(0, FRAME_BYTES_32MS);
      this.inboundBuffer = this.inboundBuffer.subarray(FRAME_BYTES_32MS);
      this.ws.send(frame, { binary: true });
    }
  }

  sendJson(payload: Record<string, unknown>): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(JSON.stringify(payload));
  }

  close(): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.close(1000, "Telephony call ended");
    }
    this.ws = null;
  }
}
