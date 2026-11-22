import type { FastifyInstance } from "fastify";
import type WebSocket from "ws";
import { OrchestratorBridge } from "../bridge/orchestrator_ws.js";
import { downsample16kTo8k, upsample8kTo16k } from "../codecs/mulaw_pcm.js";

/**
 * Adaptateur Azure Communication Services (ACS) Call Automation Audio Streaming.
 * Supporte l'audio PCM 16 kHz natif ACS (ou 8 kHz avec rééchantillonnage automatique)
 * ainsi que la commande StopAudio en cas de barge-in.
 */
export function registerAcsRoutes(app: FastifyInstance, orchestratorWsUrl: string): void {
  app.get("/telephony/acs/stream", { websocket: true }, (socket: WebSocket) => {
    let bridge: OrchestratorBridge | null = null;
    let acsSampleRate = 16000;

    socket.on("message", async (raw) => {
      try {
        const msg = JSON.parse(raw.toString("utf-8")) as Record<string, any>;
        const kind = String(msg.kind || "");

        if (kind === "AudioMetadata") {
          acsSampleRate = Number(msg.audioMetadata?.sampleRate || 16000);
          bridge = new OrchestratorBridge(orchestratorWsUrl, "acs", "fr", {
            onPcm16kOut: (pcm16k) => {
              if (socket.readyState !== socket.OPEN) return;
              let outBuf: Buffer<ArrayBufferLike> = pcm16k;
              if (acsSampleRate === 8000) {
                const samples = new Int16Array(pcm16k.buffer, pcm16k.byteOffset, Math.floor(pcm16k.length / 2));
                const down = downsample16kTo8k(samples);
                outBuf = Buffer.from(down.buffer, down.byteOffset, down.byteLength);
              }
              socket.send(
                JSON.stringify({
                  kind: "AudioData",
                  audioData: { data: outBuf.toString("base64") },
                }),
              );
            },
            onClearAudio: () => {
              if (socket.readyState === socket.OPEN) {
                socket.send(JSON.stringify({ kind: "StopAudio", stopAudio: {} }));
              }
            },
          });
          await bridge.connect();
        } else if (kind === "AudioData" && bridge) {
          const dataB64 = String(msg.audioData?.data || "");
          if (!dataB64) return;
          let buf: Buffer<ArrayBufferLike> = Buffer.from(dataB64, "base64");
          if (acsSampleRate === 8000) {
            const s8 = new Int16Array(buf.buffer, buf.byteOffset, Math.floor(buf.length / 2));
            const s16 = upsample8kTo16k(s8);
            buf = Buffer.from(s16.buffer, s16.byteOffset, s16.byteLength);
          }
          bridge.sendPcm16k(buf);
        }
      } catch (err) {
        app.log.error({ err }, "ACS stream error");
      }
    });

    socket.on("close", () => {
      bridge?.close();
      bridge = null;
    });
  });
}
