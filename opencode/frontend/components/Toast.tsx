"use client";

import { useCallback, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";

export type ToastTone = "success" | "info" | "error";
export interface ToastItem {
  id: number;
  tone: ToastTone;
  title: string;
  message?: string;
}

export function useToasts() {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const seq = useRef(0);
  const timers = useRef<Map<number, ReturnType<typeof setTimeout>>>(new Map());

  const dismiss = useCallback((id: number) => {
    const t = timers.current.get(id);
    if (t) {
      clearTimeout(t);
      timers.current.delete(id);
    }
    setToasts((prev) => prev.filter((x) => x.id !== id));
  }, []);

  const push = useCallback(
    (tone: ToastTone, title: string, message?: string) => {
      const id = ++seq.current;
      setToasts((prev) => [...prev.slice(-2), { id, tone, title, message }]);
      const timer = setTimeout(() => {
        timers.current.delete(id);
        setToasts((prev) => prev.filter((x) => x.id !== id));
      }, 5200);
      timers.current.set(id, timer);
      return id;
    },
    [],
  );

  return { toasts, push, dismiss };
}

const TONE_STYLES: Record<ToastTone, { bar: string; icon: string; Icon: typeof CheckCircle2 }> = {
  success: { bar: "bg-pine", icon: "text-pine", Icon: CheckCircle2 },
  info: { bar: "bg-copper", icon: "text-copper", Icon: Info },
  error: { bar: "bg-brick", icon: "text-brick", Icon: AlertTriangle },
};

export function ToastStack({
  toasts,
  onDismiss,
}: {
  toasts: ToastItem[];
  onDismiss: (id: number) => void;
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-none fixed bottom-5 right-5 z-[90] flex w-[min(360px,calc(100vw-2.5rem))] flex-col gap-2.5"
    >
      <AnimatePresence initial={false}>
        {toasts.map((t) => {
          const meta = TONE_STYLES[t.tone];
          return (
            <motion.div
              key={t.id}
              layout
              initial={{ opacity: 0, y: 16, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, x: 40, scale: 0.96 }}
              transition={{ type: "spring", stiffness: 420, damping: 32 }}
              className="pointer-events-auto relative flex items-start gap-3 overflow-hidden rounded-xl border border-border bg-surface py-3 pl-4 pr-3 shadow-float"
            >
              <span className={`absolute inset-y-0 left-0 w-1 ${meta.bar}`} />
              <meta.Icon className={`mt-0.5 h-[18px] w-[18px] shrink-0 ${meta.icon}`} strokeWidth={1.75} />
              <div className="min-w-0 flex-1">
                <p className="text-[13px] font-semibold leading-snug text-ink">{t.title}</p>
                {t.message && <p className="mt-0.5 text-[12px] leading-snug text-ink-muted">{t.message}</p>}
              </div>
              <button
                onClick={() => onDismiss(t.id)}
                className="rounded-md p-1 text-ink-subtle transition hover:bg-canvas hover:text-ink"
                aria-label="Dismiss notification"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
}
