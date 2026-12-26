"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { ArrowRight, CheckCircle2, KeyRound, Loader2, LockKeyhole } from "lucide-react";
import { friendlyAuthError } from "@/lib/auth";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { AuthLayout } from "./AuthLayout";
import { AuthBanner, PasswordField } from "./AuthUi";

function validateNewPassword(password: string): string | null {
  if (password.length < 8) return "Use at least 8 characters for your password.";
  if (password.length > 72) return "Keep your password under 72 characters.";
  if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) {
    return "Include at least one letter and one number in your password.";
  }
  return null;
}

export function ResetPasswordView({ email, name }: { email: string; name?: string }) {
  const router = useRouter();
  const reduced = Boolean(useReducedMotion());
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  function clearError() {
    if (error) setError(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError(null);

    const passwordIssue = validateNewPassword(password);
    if (passwordIssue) {
      setError(passwordIssue);
      return;
    }
    if (password !== confirmPassword) {
      setError("Those passwords don't match. Re-enter them.");
      return;
    }

    const client = getSupabaseBrowserClient();
    if (!client) {
      setError(friendlyAuthError("setup_required"));
      return;
    }

    setBusy(true);
    let keepBusy = false;
    try {
      const { error: updateError } = await client.auth.updateUser({ password });
      if (updateError) throw updateError;
      setSaved(true);
      keepBusy = true;
      // Invalidate sessions on other devices; keep this freshly secured session.
      try {
        await client.auth.signOut({ scope: "others" });
      } catch {
        // Non-fatal: the password is already updated.
      }
      router.replace("/dashboard");
      router.refresh();
    } catch (err) {
      setError(friendlyAuthError(err));
    } finally {
      if (!keepBusy) setBusy(false);
    }
  }

  return (
    <AuthLayout footerNote="© 2026 PayGuard MSME · Password recovery secured by Supabase Auth">
      <motion.section
        aria-labelledby="reset-title"
        initial={reduced ? false : { opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: reduced ? 0 : 0.45, ease: [0.22, 1, 0.36, 1] }}
        className="relative overflow-hidden rounded-[26px] border border-border/90 bg-surface p-6 shadow-card sm:p-7"
      >
        <span
          aria-hidden="true"
          className="absolute inset-x-0 top-0 h-1 bg-[linear-gradient(90deg,#0C353C_0%,#146664_46%,#C25E32_82%,#E5C287_100%)]"
        />

        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.2em] text-copper">
              Account recovery
            </p>
            <h2
              id="reset-title"
              className="mt-2 font-display text-[25px] font-extrabold leading-[1.08] tracking-[-0.035em] text-petrol sm:text-[28px]"
            >
              Choose a new password.
            </h2>
            <p className="mt-2 text-[12.5px] leading-relaxed text-ink-muted">
              {name ? `${name}, you're` : "You're"} verified for <span className="font-semibold text-petrol">{email}</span>.
              Save a new password and you'll land straight in your workspace.
            </p>
          </div>
          <span
            aria-hidden="true"
            className="hidden h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-petrol text-champagne shadow-[0_8px_18px_rgba(12,53,60,0.22)] sm:flex"
          >
            <KeyRound className="h-5 w-5" strokeWidth={1.75} />
          </span>
        </div>

        <AnimatePresence initial={false} mode="wait">
          {error ? (
            <motion.div
              key="reset-error"
              initial={reduced ? false : { opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduced ? { opacity: 0 } : { opacity: 0, y: -4 }}
              transition={{ duration: reduced ? 0 : 0.18, ease: "easeOut" }}
              className="mt-4"
            >
              <AuthBanner tone="error" title="Couldn't update your password">
                {error}
              </AuthBanner>
            </motion.div>
          ) : null}
          {saved ? (
            <motion.div
              key="reset-saved"
              initial={reduced ? false : { opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              className="mt-4"
            >
              <AuthBanner tone="success" title="Password updated">
                Opening your prevention dashboard…
              </AuthBanner>
            </motion.div>
          ) : null}
        </AnimatePresence>

        <form noValidate onSubmit={handleSubmit} className="mt-5 space-y-3.5">
          <PasswordField
            id="reset-password"
            label="New password"
            icon={LockKeyhole}
            value={password}
            onChange={(value) => {
              setPassword(value);
              clearError();
            }}
            show={showPassword}
            onToggleShow={() => setShowPassword((value) => !value)}
            placeholder="Minimum 8 characters"
            autoComplete="new-password"
            hint="At least 8 characters, including a letter and a number."
            disabled={busy}
          />
          <PasswordField
            id="reset-confirm-password"
            label="Confirm new password"
            icon={KeyRound}
            value={confirmPassword}
            onChange={(value) => {
              setConfirmPassword(value);
              clearError();
            }}
            show={showConfirm}
            onToggleShow={() => setShowConfirm((value) => !value)}
            placeholder="Re-enter your new password"
            autoComplete="new-password"
            disabled={busy}
          />

          <button
            type="submit"
            disabled={busy}
            className="group mt-2 inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-copper px-4 text-[13px] font-bold text-white shadow-copper transition hover:bg-[#AB4E28] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-copper/40 focus-visible:ring-offset-2 focus-visible:ring-offset-surface active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60 disabled:active:scale-100"
          >
            {busy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <CheckCircle2 className="h-4 w-4" strokeWidth={1.9} />
            )}
            {busy ? "Saving password…" : "Save password & continue"}
            {!busy ? (
              <ArrowRight
                className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-0.5"
                strokeWidth={2}
              />
            ) : null}
          </button>
        </form>

        <div className="mt-4 flex items-center justify-center">
          <Link
            href="/dashboard"
            className="text-[11.5px] font-semibold text-ink-muted underline-offset-2 transition hover:text-petrol hover:underline"
          >
            Cancel and return to workspace
          </Link>
        </div>

        <p className="mt-5 flex items-center justify-center gap-1.5 text-center text-[10px] leading-relaxed text-ink-subtle">
          <LockKeyhole className="h-3 w-3 shrink-0" strokeWidth={1.8} />
          Other signed-in devices will be signed out after this change
        </p>
      </motion.section>
    </AuthLayout>
  );
}
