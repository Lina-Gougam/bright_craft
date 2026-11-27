/**
 * Chat API client. Talks to the read-only backend endpoint POST /api/chat.
 * Frozen contract: { answer, evidence: [{source, fields}], refused }.
 * Optional extras (may be missing): intent, language, suggestions.
 * Base URL: relative ("/api/..."), like client.ts, so the Vite dev proxy forwards it to the backend.
 * Optional: set VITE_API_BASE_URL in frontend/.env to call a backend directly (then enable CORS there).
 */
export type ChatLanguage = "auto" | "fr" | "en";

export interface ChatEvidence {
  source: string;
  fields: Record<string, unknown>;
}

export interface ChatResponse {
  answer: string;
  evidence: ChatEvidence[];
  refused: boolean;
  intent?: string;
  language?: "fr" | "en";
  suggestions?: string[];
}

export class ChatApiError extends Error {
  readonly status: number | null;
  constructor(message: string, status: number | null = null) {
    super(message);
    this.name = "ChatApiError";
    this.status = status;
  }
}

const BASE_URL: string = ((import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "").replace(/\/$/, "");

const REQUEST_TIMEOUT_MS = 30_000;

export const FALLBACK_SUGGESTIONS: Record<"fr" | "en", string[]> = {
  en: [
    "What is the top incident today?",
    "How is the network doing today?",
    "How much money is at risk this week?",
    "Which channel has the most declined transactions?",
    "How is MER-1000 doing?",
    "What changed since last week?",
  ],
  fr: [
    "Quel est l'incident principal aujourd'hui ?",
    "Comment va le réseau aujourd'hui ?",
    "Combien d'argent est à risque cette semaine ?",
    "Quel canal a le plus de transactions refusées ?",
    "Comment va MER-1000 ?",
    "Qu'est-ce qui a changé depuis la semaine dernière ?",
  ],
};

function isEvidenceList(value: unknown): value is ChatEvidence[] {
  return (
    Array.isArray(value) &&
    value.every(
      (e) =>
        typeof e === "object" &&
        e !== null &&
        typeof (e as ChatEvidence).source === "string" &&
        typeof (e as ChatEvidence).fields === "object",
    )
  );
}

function parseChatResponse(data: unknown): ChatResponse {
  if (typeof data !== "object" || data === null) {
    throw new ChatApiError("Unexpected response from the server.");
  }
  const d = data as Record<string, unknown>;
  if (typeof d.answer !== "string") {
    throw new ChatApiError("The server answer has no text.");
  }
  return {
    answer: d.answer,
    evidence: isEvidenceList(d.evidence) ? d.evidence : [],
    refused: d.refused === true,
    intent: typeof d.intent === "string" ? d.intent : undefined,
    language: d.language === "fr" || d.language === "en" ? d.language : undefined,
    suggestions: Array.isArray(d.suggestions)
      ? d.suggestions.filter((s): s is string => typeof s === "string")
      : undefined,
  };
}

export async function sendChat(
  question: string,
  language: ChatLanguage,
  signal?: AbortSignal,
): Promise<ChatResponse> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const onAbort = () => controller.abort();
  signal?.addEventListener("abort", onAbort);
  try {
    const res = await fetch(`${BASE_URL}/api/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, language: language === "auto" ? null : language }),
      signal: controller.signal,
    });
    if (!res.ok) {
      throw new ChatApiError(
        res.status === 422 ? "The question was empty or invalid." : "The assistant is not available right now.",
        res.status,
      );
    }
    return parseChatResponse(await res.json());
  } catch (err) {
    if (err instanceof ChatApiError) throw err;
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ChatApiError("The request took too long or was cancelled.");
    }
    throw new ChatApiError("Cannot reach the server. Is the backend running?");
  } finally {
    window.clearTimeout(timer);
    signal?.removeEventListener("abort", onAbort);
  }
}

/** Suggested questions: from the backend if available, otherwise a built-in list. */
export async function fetchSuggestions(language: "fr" | "en"): Promise<string[]> {
  try {
    const res = await fetch(`${BASE_URL}/api/chat/suggestions?language=${language}`);
    if (!res.ok) return FALLBACK_SUGGESTIONS[language];
    const data: unknown = await res.json();
    const list = Array.isArray(data)
      ? data
      : typeof data === "object" && data !== null
        ? ((data as Record<string, unknown>).suggestions ?? (data as Record<string, unknown>).items)
        : null;
    if (Array.isArray(list)) {
      const clean = list.filter((s): s is string => typeof s === "string").slice(0, 8);
      if (clean.length > 0) return clean;
    }
  } catch {
    /* fall through to the built-in list */
  }
  return FALLBACK_SUGGESTIONS[language];
}
