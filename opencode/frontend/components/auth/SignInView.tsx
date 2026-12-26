"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  KeyRound,
  Loader2,
  LockKeyhole,
  Mail,
  ShieldCheck,
  Sparkles,
  UserRound,
} from "lucide-react";
import { friendlyAuthError } from "@/lib/auth";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { AuthLayout } from "./AuthLayout";
import { AuthBanner, PasswordField, TextField } from "./AuthUi";

type AuthMode = "signin" | "signup" | "forgot";
type BusyKind = "signin" | "signup" | "magic" | "demo" | "forgot" | null;
type Notice = { tone: "success" | "info"; title: string; body?: string };

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const COPY: Record<
  AuthMode,
  { kicker: string; title: string; subtitle: string; icon: typeof ShieldCheck }
> = {
  signin: {
    kicker: "Workspace access",
    title: "Welcome back.",
    subtitle: "Sign in to see today's at-risk invoices, pending approvals and buyer replies.",
    icon: ShieldCheck,
  },
  signup: {
    kicker: "Create your workspace",
    title: "Start preventing delays.",
    subtitle: "Set up your MSME command center in under a minute. No card, no paid APIs.",
    icon: Sparkles,
  },
  forgot: {
    kicker: "Account recovery",
    title: "Reset your password.",
    subtitle: "Enter the work email linked to your workspace and we'll send a recovery link.",
    icon: KeyRound,
  },
};

function validateNewPassword(password: string): string | null {
  if (password.length < 8) return "Use at least 8 characters for your password.";
  if (password.length > 72) return "Keep your password under 72 characters.";
  if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) {
    return "Include at least one letter and one number in your password.";
  }
  return null;
}

export interface SignInViewProps {
  configured: boolean;
  initialMode?: "signin" | "signup";
  nextPath?: string;
  initialError?: string;
  demoEmail?: string;
  demoPassword?: string;
}

export function SignInView({
  configured,
  initialMode = "signin",
  nextPath = "/dashboard",
  initialError = "",
  demoEmail = "",
  demoPassword = "",
}: SignInViewProps) {
  const router = useRouter();
  const reduced = Boolean(useReducedMotion());
  const showDemo = configured && Boolean(demoEmail && demoPassword);

  const [mode, setMode] = useState<AuthMode>(initialMode);
  const [busyKind, setBusyKind] = useState<BusyKind>(null);
  const [error, setError] = useState<string | null>(() =>
    initialError ? friendlyAuthError(initialError) : null,
  );
  const [notice, setNotice] = useState<Notice | null>(null);
  const [fullName, setFullName] = useState("");
  const [companyName, setCompanyName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  useEffect(() => {
    if (initialError) setError(friendlyAuthError(initialError));
  }, [initialError]);

  const busy = busyKind !== null;
  const copy = COPY[mode];
  const CardIcon = copy.icon;
  const fieldsDisabled = busy || !configured;
  const primaryBusyKind: BusyKind = mode === "signin" ? "signin" : mode === "signup" ? "signup" : "forgot";
  const primaryBusy = busyKind === primaryBusyKind;
  const primaryLabel =
    mode === "signin"
      ? "Sign in to workspace"
      : mode === "signup"
        ? "Create workspace account"
        : "Send reset link";
  const primaryBusyLabel =
    mode === "signin" ? "Signing in…" : mode === "signup" ? "Creating workspace…" : "Sending link…";
  const activeBanner = error
    ? { key: `error-${error}`, tone: "error" as const, title: "Couldn't complete that", body: error }
    : notice
      ? { key: `notice-${notice.title}`, tone: notice.tone, title: notice.title, body: notice.body }
      : null;

  function clearFeedback() {
    if (error) setError(null);
    if (notice) setNotice(null);
  }

  function editField(setter: (value: string) => void, value: string) {
    setter(value);
    clearFeedback();
  }

  function switchMode(next: AuthMode) {
    if (busy) return;
    setMode(next);
    clearFeedback();
    setPassword("");
    setShowPassword(false);
  }

  function enterWorkspace() {
    router.replace(nextPath);
    router.refresh();
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busyKind) return;
    clearFeedback();

    const cleanEmail = email.trim().toLowerCase();
    if (!EMAIL_PATTERN.test(cleanEmail)) {
      setError("Enter a valid work email address.");
      return;
    }
    if (!configured) {
      setError(friendlyAuthError("setup_required"));
      return;
    }
    const client = getSupabaseBrowserClient();
    if (!client) {
      setError(friendlyAuthError("setup_required"));
      return;
    }

    /* ── Forgot password: send a recovery link that returns via /auth/callback ── */
    if (mode === "forgot") {
      setBusyKind("forgot");
      try {
        const { error: resetError } = await client.auth.resetPasswordForEmail(cleanEmail, {
          redirectTo: `${window.location.origin}/auth/callback?next=${encodeURIComponent("/reset-password")}`,
        });
        if (resetError) throw resetError;
        setNotice({
          tone: "success",
          title: "Password reset link sent",
          body: `Check ${cleanEmail} for a recovery link. Open it in this browser to choose a new password.`,
        });
      } catch (err) {
        setError(friendlyAuthError(err));
      } finally {
        setBusyKind(null);
      }
      return;
    }

    /* ── Create account: API route creates the profile + confirmed user ── */
    if (mode === "signup") {
      const name = fullName.trim();
      const company = companyName.trim();
      if (name.length < 2) {
        setError("Enter your full name so approvals are attributed to you.");
        return;
      }
      if (company.length < 2) {
        setError("Enter your company or MSME name for the workspace header.");
        return;
      }
      const passwordIssue = validateNewPassword(password);
      if (passwordIssue) {
        setError(passwordIssue);
        return;
      }

      setBusyKind("signup");
      let keepBusy = false;
      try {
        const response = await fetch("/api/auth/signup", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            email: cleanEmail,
            password,
            full_name: name,
            company_name: company,
          }),
        });
        const data = (await response.json().catch(() => null)) as {
          ok?: boolean;
          confirmed?: boolean;
          error?: string;
          code?: string;
        } | null;

        if (!response.ok || !data?.ok) {
          if (response.status === 404) {
            throw new Error("The sign-up endpoint is unavailable. Restart the Next.js dev server and try again.");
          }
          const signupError = new Error(
            data?.error || `Could not create your account (HTTP ${response.status}).`,
          ) as Error & { code?: string };
          signupError.code = data?.code || "";
          throw signupError;
        }

        if (!data.confirmed) {
          setNotice({
            tone: "success",
            title: "Check your inbox",
            body: `We sent a confirmation link to ${cleanEmail}. Confirm it, then sign in below.`,
          });
          setMode("signin");
          setPassword("");
          setShowPassword(false);
          return;
        }

        const { error: signInError } = await client.auth.signInWithPassword({
          email: cleanEmail,
          password,
        });
        if (signInError) {
          setNotice({
            tone: "success",
            title: "Workspace created",
            body: "Your account is ready. Sign in below with your new password.",
          });
          setMode("signin");
          setPassword("");
          setShowPassword(false);
          return;
        }
        keepBusy = true;
        enterWorkspace();
      } catch (err) {
        setError(friendlyAuthError(err));
      } finally {
        if (!keepBusy) setBusyKind(null);
      }
      return;
    }

    /* ── Password sign-in ── */
    if (!password) {
      setError("Enter your password to continue.");
      return;
    }
    setBusyKind("signin");
    let keepBusy = false;
    try {
      const { error: signInError } = await client.auth.signInWithPassword({
        email: cleanEmail,
        password,
      });
      if (signInError) throw signInError;
      keepBusy = true;
      enterWorkspace();
    } catch (err) {
      setError(friendlyAuthError(err));
    } finally {
      if (!keepBusy) setBusyKind(null);
    }
  }

  async function handleMagicLink() {
    if (busyKind) return;
    clearFeedback();
    const cleanEmail = email.trim().toLowerCase();
    if (!EMAIL_PATTERN.test(cleanEmail)) {
      setError("Enter your work email first, then request a magic link.");
      return;
    }
    if (!configured) {
      setError(friendlyAuthError("setup_required"));
      return;
    }
    const client = getSupabaseBrowserClient();
    if (!client) {
      setError(friendlyAuthError("setup_required"));
      return;
    }
    setBusyKind("magic");
    try {
      const { error: otpError } = await client.auth.signInWithOtp({
        email: cleanEmail,
        options: {
          emailRedirectTo: `${window.location.origin}/auth/callback?next=${encodeURIComponent(nextPath)}`,
          shouldCreateUser: false,
        },
      });
      if (otpError) throw otpError;
      setNotice({
        tone: "success",
        title: "Magic link sent",
        body: `Open the link we sent to ${cleanEmail} in this browser. It signs you straight in — no password needed.`,
      });
    } catch (err) {
      setError(friendlyAuthError(err));
    } finally {
      setBusyKind(null);
    }
  }

  async function handleDemo() {
    if (busyKind || !showDemo) return;
    clearFeedback();
    if (!configured) {
      setError(friendlyAuthError("setup_required"));
      return;
    }
    const client = getSupabaseBrowserClient();
    if (!client) {
      setError(friendlyAuthError("setup_required"));
      return;
    }
    setBusyKind("demo");
    setEmail(demoEmail);
    setPassword(demoPassword);
    let keepBusy = false;
    try {
      const { error: signInError } = await client.auth.signInWithPassword({
        email: demoEmail,
        password: demoPassword,
      });
      if (signInError) throw signInError;
      keepBusy = true;
      enterWorkspace();
    } catch (err) {
      setError(friendlyAuthError(err));
    } finally {
      if (!keepBusy) setBusyKind(null);
    }
  }

  return (
    <AuthLayout>
      <motion.section
        aria-labelledby="auth-title"
        initial={reduced ? false : { opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: reduced ? 0 : 0.45, ease: [0.22, 1, 0.36, 1] }}
        className="relative overflow-hidden rounded-[26px] border border-border/90 bg-surface p-6 shadow-card sm:p-7"
      >
        <span
          aria-hidden="true"
          className="absolute inset-x-0 top-0 h-1 bg-[linear-gradient(90deg,#0C353C_0%,#146664_46%,#C25E32_82%,#E5C287_100%)]"
        />

        {mode === "forgot" ? (
          <button
            type="button"
            onClick={() => switchMode("signin")}
            disabled={busy}
            className="mb-4 inline-flex items-center gap-1.5 rounded-md text-[11.5px] font-bold text-pine transition hover:text-petrol focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine/30 disabled:opacity-60"
          >
            <ArrowLeft className="h-3.5 w-3.5" strokeWidth={2} />
            Back to sign in
          </button>
        ) : (
          <div
            role="tablist"
            aria-label="Authentication mode"
            className="grid grid-cols-2 gap-1 rounded-xl border border-border bg-canvas/80 p-1"
          >
            {(["signin", "signup"] as const).map((tab) => {
              const selected = mode === tab;
              return (
                <button
                  key={tab}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  disabled={busy}
                  onClick={() => switchMode(tab)}
                  className={`relative h-9 rounded-lg text-[12.5px] font-bold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine/30 disabled:cursor-not-allowed disabled:opacity-70 ${
                    selected ? "text-white" : "text-ink-muted hover:text-petrol"
                  }`}
                >
                  {selected ? (
                    <motion.span
                      layoutId="authModePill"
                      className="absolute inset-0 rounded-lg bg-petrol shadow-sm"
                      transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 420, damping: 34 }}
                    />
                  ) : null}
                  <span className="relative z-10">{tab === "signin" ? "Sign in" : "Create account"}</span>
                </button>
              );
            })}
          </div>
        )}

        <div className="mt-5 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.2em] text-copper">
              {copy.kicker}
            </p>
            <h2
              id="auth-title"
              className="mt-2 font-display text-[25px] font-extrabold leading-[1.08] tracking-[-0.035em] text-petrol sm:text-[28px]"
            >
              {copy.title}
            </h2>
            <p className="mt-2 text-[12.5px] leading-relaxed text-ink-muted">{copy.subtitle}</p>
          </div>
          <span
            aria-hidden="true"
            className="hidden h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-petrol text-champagne shadow-[0_8px_18px_rgba(12,53,60,0.22)] sm:flex"
          >
            <CardIcon className="h-5 w-5" strokeWidth={1.75} />
          </span>
        </div>

        {!configured ? (
          <div className="mt-5">
            <AuthBanner tone="info" title="Supabase Auth isn't configured yet">
              Add <code className="font-mono text-[10.5px] font-semibold">NEXT_PUBLIC_SUPABASE_URL</code> and{" "}
              <code className="font-mono text-[10.5px] font-semibold">NEXT_PUBLIC_SUPABASE_ANON_KEY</code> to
              frontend/.env.local, then restart the dev server.
            </AuthBanner>
          </div>
        ) : null}

        <AnimatePresence initial={false} mode="wait">
          {activeBanner ? (
            <motion.div
              key={activeBanner.key}
              initial={reduced ? false : { opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduced ? { opacity: 0 } : { opacity: 0, y: -4 }}
              transition={{ duration: reduced ? 0 : 0.18, ease: "easeOut" }}
              className="mt-4"
            >
              <AuthBanner tone={activeBanner.tone} title={activeBanner.title}>
                {activeBanner.body}
              </AuthBanner>
            </motion.div>
          ) : null}
        </AnimatePresence>

        <form noValidate onSubmit={handleSubmit} className="mt-5">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              key={mode}
              initial={reduced ? false : { opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduced ? { opacity: 0 } : { opacity: 0, y: -6 }}
              transition={{ duration: reduced ? 0 : 0.18, ease: [0.22, 1, 0.36, 1] }}
              className="space-y-3.5"
            >
              {mode === "signup" ? (
                <>
                  <TextField
                    id="auth-name"
                    name="name"
                    label="Full name"
                    icon={UserRound}
                    value={fullName}
                    onChange={(value) => editField(setFullName, value)}
                    placeholder="e.g. Rajveer Singhania"
                    autoComplete="name"
                    disabled={fieldsDisabled}
                  />
                  <TextField
                    id="auth-company"
                    name="organization"
                    label="Company / MSME name"
                    icon={Building2}
                    value={companyName}
                    onChange={(value) => editField(setCompanyName, value)}
                    placeholder="e.g. Raj Engineering Works"
                    autoComplete="organization"
                    disabled={fieldsDisabled}
                  />
                </>
              ) : null}

              <TextField
                id="auth-email"
                name="email"
                label="Work email"
                type="email"
                inputMode="email"
                icon={Mail}
                value={email}
                onChange={(value) => editField(setEmail, value)}
                placeholder="you@company.in"
                autoComplete="email"
                disabled={fieldsDisabled}
              />

              {mode === "forgot" ? (
                <p className="rounded-xl border border-border bg-canvas/70 px-3.5 py-2.5 text-[11px] leading-relaxed text-ink-muted">
                  For your security, the confirmation message is the same whether or not an account exists.
                </p>
              ) : null}

              {mode === "signin" ? (
                <PasswordField
                  id="auth-password"
                  label="Password"
                  icon={LockKeyhole}
                  value={password}
                  onChange={(value) => editField(setPassword, value)}
                  show={showPassword}
                  onToggleShow={() => setShowPassword((value) => !value)}
                  placeholder="Enter your password"
                  autoComplete="current-password"
                  disabled={fieldsDisabled}
                  labelAside={
                    <button
                      type="button"
                      onClick={() => switchMode("forgot")}
                      disabled={busy}
                      className="rounded text-[11px] font-semibold text-pine underline-offset-2 transition hover:text-petrol hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine/30 disabled:opacity-60"
                    >
                      Forgot password?
                    </button>
                  }
                />
              ) : null}

              {mode === "signup" ? (
                <PasswordField
                  id="auth-password"
                  label="Create a password"
                  icon={LockKeyhole}
                  value={password}
                  onChange={(value) => editField(setPassword, value)}
                  show={showPassword}
                  onToggleShow={() => setShowPassword((value) => !value)}
                  placeholder="Minimum 8 characters"
                  autoComplete="new-password"
                  hint="At least 8 characters, including a letter and a number."
                  disabled={fieldsDisabled}
                />
              ) : null}
            </motion.div>
          </AnimatePresence>

          <button
            type="submit"
            disabled={fieldsDisabled}
            className="group mt-5 inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-copper px-4 text-[13px] font-bold text-white shadow-copper transition hover:bg-[#AB4E28] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-copper/40 focus-visible:ring-offset-2 focus-visible:ring-offset-surface active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60 disabled:active:scale-100"
          >
            {primaryBusy ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : mode === "signup" ? (
              <Sparkles className="h-4 w-4" strokeWidth={1.9} />
            ) : mode === "forgot" ? (
              <KeyRound className="h-4 w-4" strokeWidth={1.9} />
            ) : (
              <ShieldCheck className="h-4 w-4" strokeWidth={1.9} />
            )}
            {primaryBusy ? primaryBusyLabel : primaryLabel}
            {!primaryBusy ? (
              <ArrowRight
                className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-0.5"
                strokeWidth={2}
              />
            ) : null}
          </button>

          {mode === "signin" ? (
            <>
              <div className="my-4 flex items-center gap-3" aria-hidden="true">
                <span className="h-px flex-1 bg-border" />
                <span className="font-mono text-[9px] font-semibold uppercase tracking-[0.18em] text-ink-subtle">
                  or
                </span>
                <span className="h-px flex-1 bg-border" />
              </div>

              <button
                type="button"
                onClick={handleMagicLink}
                disabled={fieldsDisabled}
                className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-xl border border-border bg-white px-4 text-[12.5px] font-bold text-petrol transition hover:border-pine/35 hover:bg-pine-soft/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine/30 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {busyKind === "magic" ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Mail className="h-4 w-4 text-pine" strokeWidth={1.75} />
                )}
                {busyKind === "magic" ? "Sending magic link…" : "Email me a magic link"}
              </button>

              {showDemo ? (
                <div className="mt-4 rounded-2xl border border-pine/20 bg-[linear-gradient(135deg,#F1F7F6_0%,#E8F2F1_52%,#FBF4E9_100%)] p-3">
                  <div className="flex flex-wrap items-center gap-3">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-petrol text-champagne shadow-sm">
                      <Sparkles className="h-4 w-4" strokeWidth={1.75} />
                    </span>
                    <div className="min-w-0 flex-1 basis-[140px]">
                      <p className="text-[12px] font-bold leading-tight text-petrol">Just exploring?</p>
                      <p className="mt-0.5 text-[10.5px] leading-snug text-ink-muted">
                        Open the seeded demo workspace — one click, no signup.
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={handleDemo}
                      disabled={fieldsDisabled}
                      className="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-petrol px-3 text-[11.5px] font-bold text-white shadow-sm transition hover:bg-pine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pine/40 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {busyKind === "demo" ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : null}
                      {busyKind === "demo" ? "Opening…" : "Open demo"}
                      {busyKind !== "demo" ? <ArrowRight className="h-3.5 w-3.5" strokeWidth={2} /> : null}
                    </button>
                  </div>
                  <p className="mt-2 flex items-center gap-1.5 font-mono text-[9.5px] font-medium text-ink-subtle">
                    <span className="h-1 w-1 rounded-full bg-pine" />
                    {demoEmail}
                  </p>
                </div>
              ) : null}
            </>
          ) : null}
        </form>

        <p className="mt-5 flex items-center justify-center gap-1.5 text-center text-[10px] leading-relaxed text-ink-subtle">
          <LockKeyhole className="h-3 w-3 shrink-0" strokeWidth={1.8} />
          Secured by Supabase Auth · Row-level security on your profile
        </p>
      </motion.section>
    </AuthLayout>
  );
}
