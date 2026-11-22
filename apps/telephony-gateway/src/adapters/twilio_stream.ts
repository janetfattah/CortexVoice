import type { FastifyInstance } from "fastify";
import type WebSocket from "ws";
import { OrchestratorBridge } from "../bridge/orchestrator_ws.js";
import { mulaw8kToPcm16k, pcm16kToMulaw8k } from "../codecs/mulaw_pcm.js";

const TWILIO_PACKET_BYTES = 160; // 20 ms @ 8 kHz µ-law

export function buildTwilioClearPayload(streamSid: string): string {
  return JSON.stringify({ event: "clear", streamSid });
}

export function registerTwilioRoutes(app: FastifyInstance, orchestratorWsUrl: string): void {
  // 1. Webhook HTTP TwiML pour les appels entrants Twilio
  app.post("/telephony/twilio/voice-webhook", async (request, reply) => {
    const host = request.headers.host || "localhost:8081";
    const proto = request.headers["x-forwarded-proto"] === "https" ? "wss" : "ws";
    const twiml = `<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Connect>
    <Stream url="${proto}://${host}/telephony/twilio/stream" />
  </Connect>
</Response>`;
    reply.type("application/xml").send(twiml);
  });

  // 2. WebSocket Twilio Media Streams bidirectionnel
  app.get("/telephony/twilio/stream", { websocket: true }, (socket: WebSocket) => {
    let streamSid = "";
    let bridge: OrchestratorBridge | null = null;
    let outboundRemainder: Buffer = Buffer.alloc(0);

    const flushMulawToTwilio = (mulawChunk: Buffer) => {
      if (!streamSid || socket.readyState !== socket.OPEN) return;
      outboundRemainder = Buffer.concat([outboundRemainder, mulawChunk]);
      while (outboundRemainder.length >= TWILIO_PACKET_BYTES) {
        const packet = outboundRemainder.subarray(0, TWILIO_PACKET_BYTES);
        outboundRemainder = outboundRemainder.subarray(TWILIO_PACKET_BYTES);
        socket.send(
          JSON.stringify({
            event: "media",
            streamSid,
            media: { payload: packet.toString("base64") },
          }),
        );
      }
    };

    socket.on("message", async (raw) => {
      try {
        const msg = JSON.parse(raw.toString("utf-8")) as Record<string, any>;
        if (msg.event === "start") {
          streamSid = String(msg.start?.streamSid || msg.streamSid || "sim-stream");
          const language = String(msg.start?.customParameters?.language || "fr");
          bridge = new OrchestratorBridge(orchestratorWsUrl, "twilio", language, {
            onPcm16kOut: (pcm16k) => {
              const mulaw = pcm16kToMulaw8k(pcm16k);
              flushMulawToTwilio(mulaw);
            },
            onClearAudio: () => {
              outboundRemainder = Buffer.alloc(0);
              if (streamSid && socket.readyState === socket.OPEN) {
                socket.send(buildTwilioClearPayload(streamSid));
              }
            },
          });
          await bridge.connect();
        } else if (msg.event === "media" && bridge) {
          const payloadB64 = String(msg.media?.payload || "");
          if (payloadB64) {
            const mulawBuf = Buffer.from(payloadB64, "base64");
            const pcm16k = mulaw8kToPcm16k(mulawBuf);
            bridge.sendPcm16k(pcm16k);
          }
        } else if (msg.event === "stop") {
          bridge?.close();
          bridge = null;
        }
      } catch (err) {
        app.log.error({ err }, "Twilio stream message error");
      }
    });

    socket.on("close", () => {
      bridge?.close();
      bridge = null;
    });
  });
}
