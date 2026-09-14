export type SupportedLanguage = "fr" | "en" | "ar";
export type ProviderProfile = "local" | "azure";
export type VoiceChannel = "web" | "twilio" | "acs" | "simulator";

export type AgentStage =
  | "idle"
  | "listening"
  | "transcribing"
  | "routing"
  | "cache_hit"
  | "retrieving_rag"
  | "calling_tool"
  | "generating"
  | "speaking"
  | "interrupted";

export interface RagSourceItem {
  title: string;
  score: number;
  snippet?: string;
}

export type ClientWsEvent =
  | {
      type: "session.config";
      language?: SupportedLanguage;
      voice_id?: string;
      barge_in?: boolean;
    }
  | { type: "text.input"; text: string }
  | { type: "control.interrupt" }
  | { type: "audio.commit" }
  | { type: "ping"; ts: number };

export type ServerWsEvent =
  | {
      type: "session.ready";
      session_id: string;
      sample_rate: number;
      provider_profile: ProviderProfile;
      language: SupportedLanguage;
    }
  | { type: "vad.state"; speaking: boolean; prob: number }
  | { type: "stt.partial"; text: string }
  | {
      type: "stt.final";
      turn_id: string;
      text: string;
      language: string;
      stt_ms: number;
    }
  | { type: "agent.state"; turn_id: string; stage: AgentStage }
  | { type: "agent.rag_sources"; turn_id: string; sources: RagSourceItem[] }
  | {
      type: "agent.tool_call";
      turn_id: string;
      tool: string;
      args: Record<string, unknown>;
      result_preview: string;
    }
  | { type: "agent.text_delta"; turn_id: string; delta: string }
  | { type: "tts.start"; turn_id: string; segment_index: number; text: string }
  | { type: "tts.end"; turn_id: string }
  | { type: "control.clear_audio"; turn_id: string; reason: string }
  | {
      type: "metrics.turn";
      turn_id: string;
      vad_endpoint_ms: number;
      stt_ms: number;
      rag_ms: number;
      llm_ttft_ms: number;
      tts_first_chunk_ms: number;
      ttfa_ms: number;
      cache_hit: boolean;
      tokens_in: number;
      tokens_out: number;
      estimated_cost_usd: number;
    }
  | { type: "error"; code: string; message: string }
  | { type: "pong"; ts: number };
