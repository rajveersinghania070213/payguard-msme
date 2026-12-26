"use client";

import { CheckCircle2, Info, ShieldCheck, TriangleAlert, X, XCircle } from "lucide-react";
import { cn } from "./ui";

export interface ToastItem {
  id: number;
  kind: "success" | "error" | "info" | "warning";
  title: string;
  message?: string;
}

export function Toasts({ toasts, onDismiss }: { toasts: ToastItem[]; onDismiss: (id: number) => void }) {
  if (!toasts.length) return null;
  return (
    <div className="pointer-events-none fixed bottom-5 right-5 z-[90] flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2">
      {toasts.map((t) => {
        const Icon =
          t.kind === "success"
            ? CheckCircle2
            : t.kind === "error"
              ? XCircle
              : t.kind === "warning"
                ? TriangleAlert
                : Info;
        const tone =
          t.kind === "success"
            ? "text-emerald-600 bg-emerald-50 ring-emerald-200"
            : t.kind === "error"
              ? "text-rose-600 bg-rose-50 ring-rose-200"
              : t.kind === "warning"
                ? "text-amber-600 bg-amber-50 ring-amber-200"
                : "text-sky-600 bg-sky-50 ring-sky-200";
        return (
          <div
            key={t.id}
            className="animate-toast-in pointer-events-auto flex items-start gap-3 rounded-xl border border-slate-200 bg-white/95 p-3.5 shadow-xl shadow-slate-900/10 backdrop-blur"
            role="status"
          >
            <span className={cn("mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg ring-1 ring-inset", tone)}>
              <Icon className="h-4 w-4" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[13px] font-semibold leading-5 text-slate-900">{t.title}</p>
              {t.message ? <p className="mt-0.5 break-words text-xs leading-5 text-slate-600">{t.message}</p> : null}
            </div>
            <button
              type="button"
              onClick={() => onDismiss(t.id)}
              className="rounded-md p-1 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"
              aria-label="Dismiss notification"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        );
      })}
    </div>
  );
}

export function GuardrailNote({ className = "" }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2 text-[11px] text-slate-500", className)}>
      <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
      Agents can only queue drafts — nothing is sent until you click <span className="font-semibold text-slate-700">Approve &amp; Dispatch</span>.
    </div>
  );
}
