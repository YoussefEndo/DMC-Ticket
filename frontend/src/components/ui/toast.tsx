"use client";

import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { cn } from "@/lib/utils";

type ToastTone = "success" | "error" | "info";

type ToastItem = {
  id: string;
  message: string;
  tone: ToastTone;
};

type ToastApi = {
  success: (message: string) => void;
  error: (message: string) => void;
  info: (message: string) => void;
  dismiss: (id: string) => void;
};

const ToastContext = createContext<ToastApi | null>(null);

const toneStyles: Record<ToastTone, string> = {
  success: "border-emerald-200 bg-emerald-50/95 text-emerald-900",
  error: "border-red-200 bg-red-50/95 text-red-900",
  info: "border-violet-200 bg-violet-50/95 text-violet-900",
};

const toneIconStyles: Record<ToastTone, string> = {
  success: "text-emerald-600",
  error: "text-red-600",
  info: "text-violet-600",
};

const toneIcons = {
  success: CheckCircle2,
  error: AlertCircle,
  info: Info,
} as const;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const idRef = useRef(0);
  const timersRef = useRef(new Map<string, ReturnType<typeof setTimeout>>());

  const dismiss = useCallback((id: string) => {
    setToasts((previous) => {
      const target = previous.find((toast) => toast.id === id);
      if (target) {
        const timer = timersRef.current.get(target.message);
        if (timer) {
          clearTimeout(timer);
          timersRef.current.delete(target.message);
        }
      }
      return previous.filter((toast) => toast.id !== id);
    });
  }, []);

  const push = useCallback((message: string, tone: ToastTone) => {
    const id = `toast-${++idRef.current}`;
    setToasts((previous) => {
      if (previous.some((toast) => toast.message === message)) {
        return previous.map((toast) =>
          toast.message === message ? { ...toast, tone } : toast,
        );
      }
      return [...previous.slice(-3), { id, message, tone }];
    });

    const existingTimer = timersRef.current.get(message);
    if (existingTimer) clearTimeout(existingTimer);
    const timer = setTimeout(() => {
      setToasts((previous) => previous.filter((toast) => toast.message !== message));
      timersRef.current.delete(message);
    }, 7000);
    timersRef.current.set(message, timer);
  }, []);

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers.values()) clearTimeout(timer);
    };
  }, []);

  const api = useMemo<ToastApi>(
    () => ({
      success: (message) => push(message, "success"),
      error: (message) => push(message, "error"),
      info: (message) => push(message, "info"),
      dismiss,
    }),
    [dismiss, push],
  );

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="pointer-events-none fixed bottom-4 right-4 z-[80] flex w-[min(92vw,360px)] flex-col gap-2 sm:bottom-6 sm:right-6"
      >
        {toasts.map((toast) => {
          const Icon = toneIcons[toast.tone];
          return (
            <div
              key={toast.id}
              role={toast.tone === "error" ? "alert" : "status"}
              className={cn(
                "pointer-events-auto flex items-start gap-2.5 rounded-lg border px-3.5 py-3 text-[13px] shadow-overlay backdrop-blur-sm animate-slide-up",
                toneStyles[toast.tone],
              )}
            >
              <Icon
                className={cn("mt-0.5 size-4 shrink-0", toneIconStyles[toast.tone])}
                aria-hidden="true"
              />
              <p className="min-w-0 flex-1 font-medium leading-snug">{toast.message}</p>
              <button
                type="button"
                onClick={() => dismiss(toast.id)}
                aria-label="Fermer la notification"
                className="-mr-1 -mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded text-current/70 transition-colors hover:bg-black/5 hover:text-current focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-current/40"
              >
                <X className="size-3.5" aria-hidden="true" />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastApi {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error("useToast must be used within a ToastProvider");
  }
  return context;
}
