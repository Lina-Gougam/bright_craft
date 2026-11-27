import { useCallback, useEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { ChatApiError, fetchSuggestions, sendChat } from "../api/chatApi";
import type { ChatEvidence, ChatLanguage } from "../api/chatApi";
import "./ChatDrawer.css";

interface Message {
  id: number;
  role: "user" | "assistant";
  text: string;
  evidence?: ChatEvidence[];
  refused?: boolean;
  error?: boolean;
  retryQuestion?: string;
}

const LABELS = {
  en: {
    open: "Ask the dashboard",
    title: "Ask the dashboard",
    subtitle: "Read-only. Answers come from the platform's computed data.",
    placeholder: "Type a question…",
    send: "Send",
    close: "Close",
    clear: "Clear",
    thinking: "Looking at the data…",
    evidence: "Evidence",
    refused: "Not answered",
    error: "Problem",
    retry: "Try again",
    suggestions: "Try a question",
    language: "Language",
    auto: "Auto",
    empty: "Ask about incidents, merchants, channels, impact or forecasts.",
  },
  fr: {
    open: "Interroger le tableau de bord",
    title: "Interroger le tableau de bord",
    subtitle: "Lecture seule. Les réponses viennent des données calculées par la plateforme.",
    placeholder: "Tapez une question…",
    send: "Envoyer",
    close: "Fermer",
    clear: "Effacer",
    thinking: "Analyse des données…",
    evidence: "Preuves",
    refused: "Sans réponse",
    error: "Problème",
    retry: "Réessayer",
    suggestions: "Essayez une question",
    language: "Langue",
    auto: "Auto",
    empty: "Posez une question sur les incidents, les commerçants, les canaux, l'impact ou les prévisions.",
  },
} as const;

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "n/a";
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : String(Math.round(value * 1000) / 1000);
  if (typeof value === "string" || typeof value === "boolean") return String(value);
  const json = JSON.stringify(value);
  return json.length > 140 ? `${json.slice(0, 140)}…` : json;
}

export default function ChatDrawer() {
  const [open, setOpen] = useState(false);
  const [language, setLanguage] = useState<ChatLanguage>("auto");
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const nextId = useRef(1);
  const inputRef = useRef<HTMLInputElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const uiLang: "fr" | "en" = language === "fr" ? "fr" : "en";
  const t = LABELS[uiLang];

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    void fetchSuggestions(uiLang).then((list) => {
      if (!cancelled) setSuggestions(list);
    });
    return () => {
      cancelled = true;
    };
  }, [open, uiLang]);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages, loading]);

  useEffect(() => () => abortRef.current?.abort(), []);

  const ask = useCallback(
    async (rawQuestion: string) => {
      const question = rawQuestion.trim();
      if (!question || loading) return;
      setMessages((m) => [...m, { id: nextId.current++, role: "user", text: question }]);
      setInput("");
      setLoading(true);
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      try {
        const res = await sendChat(question, language, controller.signal);
        setMessages((m) => [
          ...m,
          { id: nextId.current++, role: "assistant", text: res.answer, evidence: res.evidence, refused: res.refused },
        ]);
        if (res.suggestions && res.suggestions.length > 0) setSuggestions(res.suggestions.slice(0, 8));
      } catch (err) {
        const message = err instanceof ChatApiError ? err.message : "Unexpected error.";
        setMessages((m) => [
          ...m,
          { id: nextId.current++, role: "assistant", text: message, error: true, retryQuestion: question },
        ]);
      } finally {
        setLoading(false);
        inputRef.current?.focus();
      }
    },
    [language, loading],
  );

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void ask(input);
    }
  };

  const onDrawerKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    if (e.key === "Escape") setOpen(false);
  };

  return (
    <>
      {!open && (
        <button type="button" className="sc-fab" onClick={() => setOpen(true)} aria-label={t.open}>
          <span aria-hidden="true">💬</span> {t.open}
        </button>
      )}
      {open && (
        <aside className="sc-drawer" role="dialog" aria-label={t.title} onKeyDown={onDrawerKeyDown}>
          <header className="sc-header">
            <div>
              <h2 className="sc-title">{t.title}</h2>
              <p className="sc-subtitle">{t.subtitle}</p>
            </div>
            <button type="button" className="sc-btn" onClick={() => setOpen(false)} aria-label={t.close}>
              ✕ {t.close}
            </button>
          </header>

          <div className="sc-toolbar">
            <label>
              {t.language}{" "}
              <select value={language} onChange={(e) => setLanguage(e.target.value as ChatLanguage)}>
                <option value="auto">{t.auto}</option>
                <option value="en">English</option>
                <option value="fr">Français</option>
              </select>
            </label>
            <button type="button" className="sc-btn" onClick={() => setMessages([])} disabled={messages.length === 0}>
              {t.clear}
            </button>
          </div>

          <div className="sc-messages" aria-live="polite">
            {messages.length === 0 && <p className="sc-empty">{t.empty}</p>}
            {messages.map((m) => (
              <div key={m.id} className={`sc-msg sc-msg-${m.role}${m.error ? " sc-msg-error" : ""}${m.refused ? " sc-msg-refused" : ""}`}>
                {m.role === "assistant" && (m.refused || m.error) && (
                  <strong className="sc-tag">
                    {m.error ? `⚠ ${t.error}` : `⛔ ${t.refused}`}
                  </strong>
                )}
                <p className="sc-text">{m.text}</p>
                {m.evidence && m.evidence.length > 0 && (
                  <details className="sc-evidence">
                    <summary>
                      {t.evidence} ({m.evidence.length})
                    </summary>
                    <ul>
                      {m.evidence.map((ev, i) => (
                        <li key={`${ev.source}-${i}`}>
                          <code>{ev.source}</code>
                          <dl>
                            {Object.entries(ev.fields).map(([k, v]) => (
                              <div key={k}>
                                <dt>{k}</dt>
                                <dd>{formatValue(v)}</dd>
                              </div>
                            ))}
                          </dl>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
                {m.retryQuestion && (
                  <button type="button" className="sc-btn" onClick={() => void ask(m.retryQuestion as string)} disabled={loading}>
                    ↻ {t.retry}
                  </button>
                )}
              </div>
            ))}
            {loading && <p className="sc-loading">{t.thinking}</p>}
            <div ref={endRef} />
          </div>

          {suggestions.length > 0 && (
            <div className="sc-suggestions">
              <p>{t.suggestions}</p>
              <div className="sc-chips">
                {suggestions.map((s) => (
                  <button key={s} type="button" className="sc-chip" onClick={() => void ask(s)} disabled={loading}>
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          <footer className="sc-footer">
            <input
              ref={inputRef}
              className="sc-input"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={onKeyDown}
              placeholder={t.placeholder}
              aria-label={t.placeholder}
              maxLength={500}
              disabled={loading}
            />
            <button type="button" className="sc-btn sc-btn-primary" onClick={() => void ask(input)} disabled={loading || input.trim() === ""}>
              {t.send}
            </button>
          </footer>
        </aside>
      )}
    </>
  );
}
