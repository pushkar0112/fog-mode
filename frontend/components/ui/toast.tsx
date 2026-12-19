"use client";

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { CheckCircle2, Info, X, XCircle } from "lucide-react";
import { cn } from "@/lib/cn";

type ToastTone = "success" | "error" | "info";

interface Toast {
  id: number;
  title: string;
  message?: string;
  tone: ToastTone;
}

interface ToastContextValue {
  toast: (input: { title: string; message?: string; tone?: ToastTone }) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

let counter = 0;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((item) => item.id !== id));
  }, []);

  const toast = useCallback(
    ({ title, message, tone = "success" }: { title: string; message?: string; tone?: ToastTone }) => {
      counter += 1;
      const id = counter;
      setToasts((current) => [...current.slice(-2), { id, title, message, tone }]);
      window.setTimeout(() => dismiss(id), 5200);
    },
    [dismiss],
  );

  const value = useMemo(() => ({ toast }), [toast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 bottom-4 z-[90] flex flex-col items-center gap-2 px-4 sm:bottom-6 sm:left-auto sm:right-6 sm:items-end"
      >
        {toasts.map((item) => (
          <div
            key={item.id}
            className={cn(
              "pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-2xl border bg-white p-4 shadow-[0_24px_60px_-30px_rgba(6,21,18,0.55)]",
              item.tone === "success" && "border-signal-200",
              item.tone === "error" && "border-[#f4bfcd]",
              item.tone === "info" && "border-ink-900/12",
            )}
          >
            <span
              className={cn(
                "mt-0.5 shrink-0",
                item.tone === "success" && "text-signal-600",
                item.tone === "error" && "text-[#b02446]",
                item.tone === "info" && "text-ink-500",
              )}
            >
              {item.tone === "success" ? (
                <CheckCircle2 className="h-5 w-5" />
              ) : item.tone === "error" ? (
                <XCircle className="h-5 w-5" />
              ) : (
                <Info className="h-5 w-5" />
              )}
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold text-ink-900">{item.title}</p>
              {item.message ? (
                <p className="mt-0.5 text-xs leading-relaxed text-ink-500">{item.message}</p>
              ) : null}
            </div>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => dismiss(item.id)}
              className="rounded-full p-1 text-ink-300 transition-colors hover:bg-mist-100 hover:text-ink-600"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error("useToast must be used inside ToastProvider");
  }
  return context;
}
