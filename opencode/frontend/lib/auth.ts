import type { User } from "@supabase/supabase-js";

export interface ProfileRow {
  email?: string | null;
  full_name?: string | null;
  company_name?: string | null;
  role?: string | null;
}

export interface SessionUser {
  id: string;
  email: string;
  name: string;
  company: string;
  role: string;
  initials: string;
  avatarUrl: string | null;
}

function cleanText(value: unknown, fallback = ""): string {
  return typeof value === "string" && value.trim() ? value.trim() : fallback;
}

function titleCaseLocalPart(local: string): string {
  const words = local.replace(/[._-]+/g, " ").replace(/\d+/g, " ").trim();
  if (!words) return "Operator";
  return words
    .split(/\s+/)
    .slice(0, 3)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
    .join(" ");
}

export function initialsFromName(name: string, email = ""): string {
  const source = name.trim() || email.split("@")[0] || "PayGuard";
  const words = source.split(/\s+/).filter(Boolean);
  if (words.length >= 2) {
    return `${words[0][0] ?? ""}${words[words.length - 1][0] ?? ""}`.toUpperCase();
  }
  return source.replace(/[^a-zA-Z0-9]/g, "").slice(0, 2).toUpperCase() || "PG";
}

/** Convert a Supabase auth user + optional payguard_profiles row into the UI session shape. */
export function toSessionUser(user: User, profile?: ProfileRow | null): SessionUser {
  const meta = (user.user_metadata ?? {}) as Record<string, unknown>;
  const email = cleanText(user.email, cleanText(profile?.email));
  const localPart = email.split("@")[0] || "operator";
  const metaName = cleanText(meta.full_name) || cleanText(meta.name);
  const name = cleanText(profile?.full_name) || metaName || titleCaseLocalPart(localPart);
  // Never invent a company name: a brand-new workspace shows the user's own (possibly blank)
  // identity until they add it on the dashboard.
  const company = cleanText(profile?.company_name) || cleanText(meta.company_name);
  const role = (cleanText(profile?.role) || cleanText(meta.role) || "owner").toLowerCase();
  const avatarUrl = cleanText(meta.avatar_url) || null;
  return {
    id: user.id,
    email,
    name,
    company,
    role,
    initials: initialsFromName(name, email),
    avatarUrl,
  };
}

/**
 * Only allow same-origin relative redirect targets. Blocks protocol-relative
 * URLs, auth loops, backslash tricks and control characters.
 */
export function safeNextPath(raw: string | null | undefined, fallback = "/dashboard"): string {
  if (!raw) return fallback;
  let value = raw.trim();
  try {
    value = decodeURIComponent(value);
  } catch {
    // Keep the raw value; it will fail the checks below if malformed.
  }
  if (!value.startsWith("/") || value.startsWith("//") || value.includes("\\") || /[\u0000-\u001f\u007f]/.test(value)) {
    return fallback;
  }
  if (/^\/(signin|auth|api)(\/|$|\?)/.test(value)) return fallback;
  return value;
}

/** Map Supabase Auth error messages/codes to calm, actionable UI copy. */
export function friendlyAuthError(input: unknown): string {
  const raw =
    typeof input === "string"
      ? input
      : input && typeof input === "object" && "message" in input
        ? String((input as { message?: unknown }).message ?? "")
        : "";
  const code =
    input && typeof input === "object" && "code" in input ? String((input as { code?: unknown }).code ?? "") : "";
  const msg = raw.toLowerCase();

  // Special codes passed from server redirects.
  if (raw === "callback_failed") return "That sign-in link is invalid or has expired. Request a new one and try again.";
  if (raw === "reset_session") return "Your password-reset link has expired. Request a fresh reset email and try again.";
  if (raw === "setup_required") return "Supabase Auth is not configured yet. Add your project URL and anon key to frontend/.env.local and restart the dev server.";

  if (msg.includes("invalid login credentials") || code === "invalid_credentials") {
    return "That email and password don't match. Check them, or create a free account instead.";
  }
  if (msg.includes("email not confirmed") || code === "email_not_confirmed") {
    return "This email isn't confirmed yet. Confirm it from your inbox, or ask the workspace owner to approve your account.";
  }
  if (msg.includes("already been registered") || msg.includes("already registered") || code === "user_already_exists" || code === "email_exists") {
    return "An account with this email already exists. Switch to Sign in instead.";
  }
  if (msg.includes("password should be at least") || msg.includes("password is too short") || code === "weak_password") {
    return "Use at least 8 characters for your password, including a letter and a number.";
  }
  if (msg.includes("should be different from the old password")) {
    return "Choose a password that's different from your previous one.";
  }
  if (msg.includes("auth session missing") || msg.includes("session from session_id claim in jwt does not exist")) {
    return "Your session has expired. Request a fresh password-reset email and try again.";
  }
  if (msg.includes("unable to validate email") || msg.includes("invalid email") || code === "email_address_invalid") {
    return "That email address doesn't look right. Check it and try again.";
  }
  if (msg.includes("for security purposes") || msg.includes("rate limit") || code === "over_request_rate_limit") {
    return "Too many attempts in a row. Wait a minute, then try again.";
  }
  if (msg.includes("signups not allowed for otp") || code === "otp_disabled") {
    return "No account exists for that email yet. Create your workspace first, then request a magic link.";
  }
  if (msg.includes("signups not allowed") || msg.includes("signup is disabled") || code === "signup_disabled") {
    return "New sign-ups are disabled for this project. Contact the workspace owner.";
  }
  if (msg.includes("failed to fetch") || msg.includes("networkerror") || msg.includes("load failed") || msg.includes("fetch failed")) {
    return "Can't reach Supabase Auth right now. Check your connection and try again.";
  }
  if (msg.includes("cannot reach the payguard backend")) {
    return raw;
  }
  return raw || "Something went wrong. Please try again.";
}

/** Display label for a workspace's company (never a hard-coded sample company). */
export function companyLabel(user: { company?: string | null; name?: string | null } | null | undefined): string {
  const company = (user?.company || "").trim();
  if (company) return company;
  const name = (user?.name || "").trim();
  return name ? `${name.split(/\s+/)[0]}'s workspace` : "Your workspace";
}

/** Human-friendly label for a profile role stored in payguard_profiles. */
export function roleLabel(role: string): string {
  const key = role.trim().toLowerCase();
  if (!key) return "Owner";
  const known: Record<string, string> = {
    owner: "Owner",
    admin: "Admin",
    approver: "Approver",
    finance: "Finance",
    member: "Member",
  };
  return known[key] ?? key.charAt(0).toUpperCase() + key.slice(1);
}
