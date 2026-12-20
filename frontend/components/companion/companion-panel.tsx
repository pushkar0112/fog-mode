"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Bot,
  Check,
  Compass,
  Info,
  MessageCircle,
  Send,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { api } from "@/services/api";
import type { CompanionAction, CompanionMeta, CompanionReply } from "@/types/api";
import { cn } from "@/lib/cn";
import { useToast } from "@/components/ui/toast";
import { Button } from "@/components/ui/button";

interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  reply?: CompanionReply;
  error?: boolean;
}

function actionKey(messageId: number, index: number) {
  return `${messageId}:${index}`;
}

export function CompanionPanel({
  journeyId,
  onChanged,
}: {
  journeyId: string;
  onChanged: () => Promise<void>;
}) {
  const router = useRouter();
  const { toast } = useToast();
  const [open, setOpen] = useState(false);
  const [meta, setMeta] = useState<CompanionMeta | null>(null);
  const [metaError, setMetaError] = useState<string | null>(null);
  const [speechStatus,setSpeechStatus]=useState("");
  const [language, setLanguage] = useState("en");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [actionState, setActionState] = useState<Record<string, "applied" | "cancelled">>({});
  const nextId = useRef(0);
  const sending = useRef(false);
  const failedPrompt = useRef<string | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const launcherRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open || meta) return;
    let cancelled = false;
    api
      .companionMeta()
      .then((data) => {
        if (!cancelled) setMeta(data);
      })
      .catch((caught) => {
        if (!cancelled) {
          setMetaError(caught instanceof Error ? caught.message : "Could not load companion settings.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [open, meta]);

  useEffect(() => {
    if (!open) return;
    inputRef.current?.focus({preventScroll:true});
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        requestAnimationFrame(()=>launcherRef.current?.focus({preventScroll:true}));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  useEffect(() => {
    if (!open || !listRef.current) return;
    listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [open, messages, busy]);

  function readReply(text:string, lang:string){
    if(!window.speechSynthesis){setSpeechStatus("Read aloud is unavailable on this device.");return}
    const voice = window.speechSynthesis.getVoices().find(v=>v.localService && v.lang.split("-")[0]===lang);
    if(!voice){setSpeechStatus("No local voice for this language. The reply is available as text.");return}
    window.speechSynthesis.cancel();
    const line=new SpeechSynthesisUtterance(text);
    line.lang=voice.lang;line.voice=voice;line.onerror=()=>setSpeechStatus("Playback unavailable.");
    setSpeechStatus("");window.speechSynthesis.speak(line);
  }
  useEffect(()=>()=>{if(open) window.speechSynthesis?.cancel()},[open]);
  function id() {
    nextId.current += 1;
    return nextId.current;
  }

  async function send(text: string, retry = false) {
    const trimmed = text.trim();
    if (!trimmed || sending.current) return;
    sending.current = true;
    failedPrompt.current = null;
    const history = (retry ? messages.slice(0, -2) : messages).slice(-6).map((message) => ({
      role: message.role,
      content: message.content.slice(0, 800),
    }));
      setMessages((current) => [...(retry ? current.slice(0, -2) : current), { id: id(), role: "user", content: trimmed }]);
    setInput("");
    setBusy(true);
    try {
      const reply = await api.companionMessage({
        message: trimmed,
        journey_id: journeyId,
        language,
        history,
      });
      setMessages((current) => [
        ...current,
        { id: id(), role: "assistant", content: reply.reply, reply },
      ]);
    } catch (caught) {
      failedPrompt.current = trimmed;
      setMessages((current) => [
        ...current,
        {
          id: id(),
          role: "assistant",
          content: caught instanceof Error ? caught.message : "The companion could not answer.",
          error: true,
        },
      ]);
    } finally {
      sending.current = false;
      setBusy(false);
    }
  }

  function openAction(action: CompanionAction) {
    const params = new URLSearchParams();
    if (action.leg_id) params.set("leg", action.leg_id);
    if (action.coach) params.set("coach", action.coach);
    if (action.berth_number !== null && action.berth_number !== undefined) {
      params.set("berth", String(action.berth_number));
    }
    params.set("view", action.type === "highlight_seat" ? "interior" : "exterior");
    router.push(`/journeys/${journeyId}/boarding?${params.toString()}`);
    setOpen(false);
  }

  async function confirmReplan(messageId: number, index: number, action: CompanionAction) {
    if (!action.analysis_id || !action.alternative_id) return;
    const key = actionKey(messageId, index);
    setActionBusy(key);
    try {
      await api.replan(journeyId, {
        analysis_id: action.analysis_id,
        alternative_id: action.alternative_id,
        confirm: true,
      });
      setActionState((current) => ({ ...current, [key]: "applied" }));
      await onChanged();
      toast({
        title: "Plan updated",
        message: `Your journey now uses ${action.train_number ?? "the confirmed alternative"}. Ticket availability is not checked.`,
        tone: "success",
      });
    } catch (caught) {
      toast({
        title: "Replan failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setActionBusy(null);
    }
  }

  function cancelReplan(messageId: number, index: number) {
    const key = actionKey(messageId, index);
    setActionState((current) => ({ ...current, [key]: "cancelled" }));
  }

  const prompts = meta?.quick_prompts[language] ?? meta?.quick_prompts.en ?? [];
  const latestReply = messages.findLast((entry) => entry.reply)?.reply;
  const providerIsGenerative = latestReply?.is_generative ?? false;
  const providerLabel = latestReply?.fallback_active
    ? "Bedrock unavailable · local answer"
    : latestReply?.provider_label ?? (meta?.generative_available
      ? "Bedrock configured · awaiting reply"
      : meta?.provider_label ?? "Checking provider…");

  return (
    <>
      {!open ? (
        <button
          ref={launcherRef}
          type="button"
          onClick={() => setOpen(true)}
          aria-label="Ask Fog Companion"
          aria-expanded={open}
          className="companion-launch inline-flex w-full items-center justify-center lg:w-auto gap-2 rounded-full bg-[#0d1b33] px-4 py-3 text-xs font-semibold text-white shadow-[0_18px_40px_-16px_rgba(8,19,38,0.9)] transition-transform hover:scale-[1.02] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#f6b24a]"
        >
          <Sparkles className="h-4 w-4 text-[#f6b24a]" />
          Ask Fog Companion
        </button>
      ) : null}

      {open ? (
        <section
          role="dialog"
          aria-label="Fog Companion"
          aria-modal="false"
          data-testid="companion-panel"
          className="fixed bottom-20 left-3 right-3 z-50 flex max-h-[min(78dvh,calc(100dvh-7rem))] flex-col overflow-hidden rounded-3xl border border-ink-900/10 bg-white shadow-[0_30px_80px_-30px_rgba(8,19,38,0.7)] sm:bottom-24 sm:left-auto sm:right-6 sm:w-[400px]"
        >
          <header className="flex items-start justify-between gap-3 bg-[#081326] px-4 py-3.5 text-white">
            <div className="min-w-0">
              <p className="flex items-center gap-2 text-sm font-semibold">
                <Bot className="h-4 w-4 text-[#f6b24a]" /> Fog Companion
              </p>
              <p className="mt-0.5 text-[10px] leading-relaxed text-white/60">
                Contextual assistant · uses only your journey data
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                requestAnimationFrame(()=>launcherRef.current?.focus({preventScroll:true}));
              }}
              aria-label="Close companion"
              className="rounded-full p-1.5 text-white/70 transition-colors hover:bg-white/10 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </header>

          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-ink-900/[0.06] bg-white px-4 py-2.5">
            <span
              data-testid="companion-provider"
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.1em]",
                providerIsGenerative
                  ? "border-signal-200 bg-signal-50 text-signal-700"
                  : "border-[#ead9a8] bg-[#fdf7e7] text-[#8a5a00]",
              )}
            >
              {providerIsGenerative ? (
                <Sparkles className="h-3 w-3" />
              ) : (
                <ShieldAlert className="h-3 w-3" />
              )}
              {providerLabel}
            </span>
            <div className="flex items-center gap-1" role="group" aria-label="Reply language">
              {(meta?.languages ?? [
                { code: "en", name: "English", native_name: "English" },
                { code: "hi", name: "Hindi", native_name: "हिन्दी" },
                { code: "te", name: "Telugu", native_name: "తెలుగు" },
              ]).map((item) => (
                <button
                  key={item.code}
                  type="button"
                  aria-pressed={language === item.code}
                  onClick={() => setLanguage(item.code)}
                  className={cn(
                    "rounded-full px-2.5 py-1 text-[10px] font-semibold transition-colors",
                    language === item.code
                      ? "bg-[#0d1b33] text-white"
                      : "text-ink-500 hover:bg-mist-100",
                  )}
                >
                  {item.native_name}
                </button>
              ))}
            </div>
          </div>

          <div
            ref={listRef}
            className="min-h-[180px] flex-1 space-y-3 overflow-y-auto bg-mist-50 px-4 py-4"
            aria-live="polite"
          >
            {metaError ? (
              <p className="rounded-xl border border-[#f4bfcd] bg-white px-3 py-2 text-xs text-[#b02446]">
                {metaError}
              </p>
            ) : null}
            {messages.length === 0 ? (
              <div className="space-y-3">
                <p className="text-xs leading-relaxed text-ink-600">
                  Ask about connection risk, train status, Rescue Mode alternatives, or your
                  booked coach and berth. I answer from the real backend tools and never invent
                  trains or availability.
                </p>
                <div className="space-y-1.5">
                  {prompts.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      onClick={() => send(prompt)}
                      className="block w-full rounded-xl border border-ink-900/10 bg-white px-3 py-2 text-left text-xs font-medium text-ink-700 transition-colors hover:border-[#f6b24a] hover:bg-white"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            {messages.map((message) => (
              <div
                key={message.id}
                className={cn("flex", message.role === "user" ? "justify-end" : "justify-start")}
              >
                <div
                  className={cn(
                    "max-w-[88%] space-y-2 rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed",
                    message.role === "user"
                      ? "bg-[#0d1b33] text-white"
                      : message.error
                        ? "border border-[#f4bfcd] bg-white text-[#b02446]"
                        : "border border-ink-900/[0.08] bg-white text-ink-700",
                  )}
                >
                  <p lang={message.reply?.language} className="whitespace-pre-wrap break-words">{message.content}</p>
                  {message.error && message.id === messages.at(-1)?.id && failedPrompt.current && (
                    <button type="button" className="font-semibold underline" onClick={() => {
                      const prompt = failedPrompt.current;
                      if (!prompt) return;
                      send(prompt, true);
                    }}>Retry question</button>
                  )}
                  {message.reply ? (
                    <>
                      <p className="font-mono text-[9px] uppercase tracking-[0.1em] text-ink-400">
                        {message.reply.provider_label}
                        {message.reply.fallback_active ? " · fallback" : ""}
                      </p>
                      {message.reply.tool_calls.length > 0 && (
                        <details className="text-xs text-ink-600">
                          <summary className="cursor-pointer py-1 font-semibold">What I checked</summary>
                          <ul className="space-y-1">
                            {message.reply.tool_calls.map((call, index) => (
                              <li key={index}>
                                {call.name.replaceAll("_", " ")} · {call.ok ? call.summary : "Unavailable"}
                              </li>
                            ))}
                          </ul>
                        </details>
                      )}
                      <button type="button" className="underline" onClick={()=>readReply(message.content, message.reply?.language??language)}>Read aloud</button>
                      {speechStatus && <p role="status">{speechStatus}</p>}
                      {message.reply.actions.length ? (
                        <div className="flex flex-col gap-1.5 pt-1">
                          {message.reply.actions.map((action, index) =>
                            action.type === "replan" ? (
                              <ReplanAction
                                key={`${action.type}-${index}`}
                                action={action}
                                state={actionState[actionKey(message.id, index)]}
                                busy={actionBusy === actionKey(message.id, index)}
                                onConfirm={() => confirmReplan(message.id, index, action)}
                                onCancel={() => cancelReplan(message.id, index)}
                              />
                            ) : (
                              <Button
                                key={`${action.type}-${index}`}
                                type="button"
                                variant="secondary"
                                size="sm"
                                className="justify-start text-left"
                                onClick={() => openAction(action)}
                                icon={
                                  action.type === "highlight_seat" || action.type === "highlight_coach" ? (
                                    <Compass className="h-3.5 w-3.5" />
                                  ) : (
                                    <MessageCircle className="h-3.5 w-3.5" />
                                  )
                                }
                              >
                                {action.label}
                              </Button>
                            ),
                          )}
                        </div>
                      ) : null}
                    </>
                  ) : null}
                </div>
              </div>
            ))}

            {busy ? (
              <p className="font-mono text-[10px] uppercase tracking-[0.12em] text-ink-400">
                Checking your journey data…
              </p>
            ) : null}
          </div>

          <form
            onSubmit={(event) => {
              event.preventDefault();
              send(input);
            }}
            className="border-t border-ink-900/[0.06] bg-white px-3.5 py-3"
          >
            <div className="flex items-center gap-2">
              <label htmlFor="companion-input" className="sr-only">
                Message Fog Companion
              </label>
              <input
                ref={inputRef}
                id="companion-input"
                data-testid="companion-input"
                type="text"
                value={input}
                maxLength={meta?.limits.max_message_chars ?? 1200}
                onChange={(event) => setInput(event.target.value)}
                placeholder="Ask about risk, trains, alternatives or boarding…"
                autoComplete="off"
                className="min-w-0 flex-1 rounded-full border border-ink-900/10 bg-mist-50 px-3.5 py-2 text-xs text-ink-900 placeholder:text-ink-300 focus:border-[#f6b24a] focus:outline-none"
              />
              <button
                type="submit"
                data-testid="companion-send"
                aria-label="Send message"
                disabled={busy || !input.trim()}
                className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#0d1b33] text-white transition-colors hover:bg-[#16264a] disabled:cursor-not-allowed disabled:opacity-40"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
            <p className="mt-2 flex items-start gap-1.5 text-[9px] leading-relaxed text-ink-400">
              <Info className="mt-0.5 h-3 w-3 shrink-0" />
              <span>
                Answers use only your journey data and the backend risk engine. No seat, berth
                or ticket availability is claimed. Plan changes need your confirmation. Speech playback depends on installed local voices.
              </span>
            </p>
          </form>
        </section>
      ) : null}
    </>
  );
}

function ReplanAction({
  action,
  state,
  busy,
  onConfirm,
  onCancel,
}: {
  action: CompanionAction;
  state?: "applied" | "cancelled";
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (state === "applied") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-signal-50 px-3 py-1.5 text-[11px] font-semibold text-signal-700">
        <Check className="h-3.5 w-3.5" /> Replan confirmed
      </span>
    );
  }
  if (state === "cancelled") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-mist-100 px-3 py-1.5 text-[11px] font-semibold text-ink-500">
        Replan cancelled — no changes made
      </span>
    );
  }
  return (
    <div className="rounded-xl border border-[#ead9a8] bg-[#fdf7e7] p-2.5">
      <p className="text-[10px] leading-relaxed text-[#8a5a00]">
        Plan change needs your explicit confirmation. Ticket availability is not checked.
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant="primary"
          size="sm"
          loading={busy}
          onClick={onConfirm}
        >
          {action.label}
        </Button>
        <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
