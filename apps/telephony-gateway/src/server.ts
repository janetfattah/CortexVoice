import Fastify from "fastify";
import websocket from "@fastify/websocket";
import { registerAcsRoutes } from "./adapters/acs_stream.js";
import { registerTwilioRoutes } from "./adapters/twilio_stream.js";

const PORT = Number(process.env.TELEPHONY_GATEWAY_PORT || 8081);
const ORCHESTRATOR_WS_URL = process.env.ORCHESTRATOR_WS_URL || "ws://localhost:8000/ws/voice";

export async function buildServer() {
  const app = Fastify({ logger: true });
  await app.register(websocket);

  app.get("/health", async () => ({
    status: "ok",
    service: "cortexvoice-telephony-gateway",
    orchestrator_ws_url: ORCHESTRATOR_WS_URL,
  }));

  registerTwilioRoutes(app, ORCHESTRATOR_WS_URL);
  registerAcsRoutes(app, ORCHESTRATOR_WS_URL);

  return app;
}

async function main() {
  const app = await buildServer();
  await app.listen({ port: PORT, host: "0.0.0.0" });
}

if (process.argv[1]?.endsWith("server.ts") || process.argv[1]?.endsWith("server.js")) {
  main().catch((err) => {
    console.error(err);
    process.exit(1);
  });
}
