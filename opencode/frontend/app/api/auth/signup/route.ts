import { NextResponse } from "next/server";
import { SUPABASE_ANON_KEY, SUPABASE_CONFIGURED, SUPABASE_URL } from "@/lib/supabase/config";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function clean(value: unknown, maxLength: number): string {
  return typeof value === "string" ? value.trim().replace(/\s+/g, " ").slice(0, maxLength) : "";
}

function asString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function passwordIssue(password: string): string | null {
  if (password.length < 8) return "Use at least 8 characters for your password.";
  if (password.length > 72) return "Keep your password under 72 characters.";
  if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) {
    return "Include at least one letter and one number in your password.";
  }
  return null;
}

function originOf(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    return new URL(value).origin;
  } catch {
    return null;
  }
}

/** Reject cross-site form posts so the service-role key can't be abused from another origin. */
function isSameOrigin(request: Request): boolean {
  const rawOrigin = request.headers.get("origin");
  if (!rawOrigin) return true; // Same-origin fetches always send Origin; curl/server calls may not.
  const candidate = originOf(rawOrigin);
  if (!candidate) return false;
  const allowed = new Set<string>();
  const requestOrigin = originOf(request.url);
  if (requestOrigin) allowed.add(requestOrigin);
  const siteOrigin = originOf(process.env.NEXT_PUBLIC_SITE_URL);
  if (siteOrigin) allowed.add(siteOrigin);
  return allowed.has(candidate);
}

async function parseJson(response: Response): Promise<Record<string, unknown> | null> {
  try {
    const data: unknown = await response.json();
    return data && typeof data === "object" ? (data as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

function upstreamError(data: Record<string, unknown> | null): { code: string; message: string } {
  return {
    code: asString(data?.error_code) || asString(data?.code),
    message: asString(data?.msg) || asString(data?.message) || asString(data?.error_description),
  };
}

function isDuplicateEmail(code: string, message: string): boolean {
  return code === "email_exists" || code === "user_already_exists" || /already (been )?registered/i.test(message);
}

/**
 * Create a PayGuard workspace account.
 *
 * When SUPABASE_SERVICE_ROLE_KEY is present (local demo / pilot), accounts are
 * created pre-confirmed through the Supabase Admin API so a tester can sign up
 * and immediately enter the workspace without waiting on SMTP delivery.
 * Without it, this falls back to standard Supabase email-confirmation signup.
 */
export async function POST(request: Request) {
  if (!isSameOrigin(request)) {
    return NextResponse.json({ error: "Cross-origin sign-up requests are not allowed." }, { status: 403 });
  }
  if (!SUPABASE_CONFIGURED) {
    return NextResponse.json(
      { error: "Supabase Auth is not configured yet.", code: "setup_required" },
      { status: 503 },
    );
  }

  let body: Record<string, unknown>;
  try {
    const parsed: unknown = await request.json();
    if (!parsed || typeof parsed !== "object") throw new Error("Invalid body");
    body = parsed as Record<string, unknown>;
  } catch {
    return NextResponse.json({ error: "Please resend the form and try again." }, { status: 400 });
  }

  const email = asString(body.email).trim().toLowerCase().slice(0, 254);
  const password = asString(body.password);
  const fullName = clean(body.full_name, 80);
  const companyName = clean(body.company_name, 100);

  if (!EMAIL_RE.test(email)) {
    return NextResponse.json(
      { error: "That email address doesn't look right. Check it and try again.", code: "email_address_invalid" },
      { status: 400 },
    );
  }
  const pwIssue = passwordIssue(password);
  if (pwIssue) {
    return NextResponse.json({ error: pwIssue, code: "weak_password" }, { status: 400 });
  }
  if (fullName.length < 2) {
    return NextResponse.json({ error: "Enter your full name.", code: "full_name_required" }, { status: 400 });
  }
  if (companyName.length < 2) {
    return NextResponse.json({ error: "Enter your company or MSME name.", code: "company_required" }, { status: 400 });
  }

  const userMetadata = { full_name: fullName, company_name: companyName, role: "owner" };
  const serviceKey = (process.env.SUPABASE_SERVICE_ROLE_KEY || "").trim();

  if (serviceKey) {
    let upstream: Response;
    try {
      upstream = await fetch(`${SUPABASE_URL}/auth/v1/admin/users`, {
        method: "POST",
        headers: {
          apikey: serviceKey,
          Authorization: `Bearer ${serviceKey}`,
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify({
          email,
          password,
          email_confirm: true,
          user_metadata: userMetadata,
        }),
        cache: "no-store",
      });
    } catch {
      return NextResponse.json(
        { error: "Can't reach Supabase Auth right now. Check your connection and try again." },
        { status: 502 },
      );
    }

    const data = await parseJson(upstream);
    if (!upstream.ok || !data) {
      const { code, message } = upstreamError(data);
      if (isDuplicateEmail(code, message)) {
        return NextResponse.json(
          { error: "An account with this email already exists. Sign in instead.", code: "user_already_exists" },
          { status: 409 },
        );
      }
      if (code === "weak_password" || code === "validation_failed") {
        return NextResponse.json(
          { error: "Use at least 8 characters for your password, including a letter and a number.", code: "weak_password" },
          { status: 400 },
        );
      }
      if (upstream.status === 429) {
        return NextResponse.json(
          { error: "Too many attempts in a row. Wait a minute, then try again.", code: "over_request_rate_limit" },
          { status: 429 },
        );
      }
      return NextResponse.json(
        { error: message || "Could not create your account right now. Please try again.", code },
        { status: 502 },
      );
    }

    return NextResponse.json({ ok: true, confirmed: true, user_id: asString(data.id) }, { status: 201 });
  }

  // Fallback: regular sign-up with Supabase's email confirmation flow.
  let upstream: Response;
  try {
    upstream = await fetch(`${SUPABASE_URL}/auth/v1/signup`, {
      method: "POST",
      headers: {
        apikey: SUPABASE_ANON_KEY,
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ email, password, data: userMetadata }),
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      { error: "Can't reach Supabase Auth right now. Check your connection and try again." },
      { status: 502 },
    );
  }

  const data = await parseJson(upstream);
  if (!upstream.ok) {
    const { code, message } = upstreamError(data);
    if (isDuplicateEmail(code, message)) {
      return NextResponse.json(
        { error: "An account with this email already exists. Sign in instead.", code: "user_already_exists" },
        { status: 409 },
      );
    }
    return NextResponse.json(
      { error: message || "Could not create your account right now. Please try again.", code },
      { status: 502 },
    );
  }

  const confirmed = Boolean(data?.session);
  const user = data?.user && typeof data.user === "object" ? (data.user as Record<string, unknown>) : null;
  return NextResponse.json(
    {
      ok: true,
      confirmed,
      needs_email_confirmation: !confirmed,
      user_id: asString(data?.id) || asString(user?.id),
    },
    { status: 201 },
  );
}
