/**
 * Simulateur d'appel téléphonique local G.711 µ-law 8 kHz (test sans compte Twilio/ACS payant).
 * Envoie un flux vocal synthétique 8 kHz µ-law vers /telephony/twilio/stream et mesure la réponse.
 */
import WebSocket from "ws";
import { encodeMulawBuffer } from "../codecs/mulaw_pcm.js";

const GATEWAY_URL = process.env.GATEWAY_WS_URL || "ws://localhost:8081/telephony/twilio/stream";

async function runSimulation() {
  const ws = new WebSocket(GATEWAY_URL);
  const streamSid = `SIM-${Date.now()}`;
  let receivedMediaPackets = 0;

  ws.on("open", () => {
    console.log(`[CallSim] Connecté à ${GATEWAY_URL} (streamSid=${streamSid})`);
    ws.send(
      JSON.stringify({
        event: "start",
        streamSid,
        start: { streamSid, customParameters: { language: "fr" } },
      }),
    );

    // Génère 400 ms de voix synthétique + 600 ms de silence en G.711 µ-law 8 kHz
    const totalSamples = 8000; // 1.0 s @ 8 kHz
    const pcm8k = new Int16Array(totalSamples);
    for (let i = 0; i < 3200; i++) {
      pcm8k[i] = Math.round(10000 * Math.sin((2 * Math.PI * 320 * i) / 8000));
    }
    const mulaw = encodeMulawBuffer(pcm8k);

    let offset = 0;
    const timer = setInterval(() => {
      if (offset >= mulaw.length) {
        clearInterval(timer);
        console.log("[CallSim] Fin d'émission de la parole simulée. En attente de réponse IA...");
        setTimeout(() => {
          ws.send(JSON.stringify({ event: "stop", streamSid }));
          ws.close();
          console.log(`[CallSim] Terminé. Paquets audio µ-law reçus : ${receivedMediaPackets}`);
        }, 3000);
        return;
      }
      const pkt = mulaw.subarray(offset, offset + 160);
      offset += 160;
      ws.send(
        JSON.stringify({
          event: "media",
          streamSid,
          media: { payload: pkt.toString("base64") },
        }),
      );
    }, 20);
  });

  ws.on("message", (raw) => {
    const msg = JSON.parse(raw.toString("utf-8")) as Record<string, any>;
    if (msg.event === "media") {
      receivedMediaPackets++;
    } else if (msg.event === "clear") {
      console.log("[CallSim] Événement Barge-in CLEAR reçu !");
    }
  });
}

runSimulation().catch(console.error);
