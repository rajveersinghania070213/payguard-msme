import { createServerClient } from "@supabase/ssr";
import type { EmailOtpType } from "@supabase/supabase-js";
import { NextResponse, type NextRequest } from "next/server";
import { safeNextPath } from "@/lib/auth";
import { SUPABASE_ANON_KEY, SUPABASE_CONFIGURED, SUPABASE_URL } from "@/lib/supabase/config";

const OTP_TYPES = new Set<string>(["signup", "invite", "magiclink", "recovery", "email_change", "email"]);

/**
 * OAuth / magic-link / password-recovery landing endpoint.
 * Exchanges the one-time code (PKCE) or token hash for a cookie session, then
 * forwards the user to a sanitized same-origin path.
 */
export async function GET(request: NextRequest) {
  const { searchParams, origin } = request.nextUrl;
  const next = safeNextPath(searchParams.get("next"), "/dashboard");
  const fail = (code: string) => NextResponse.redirect(new URL(`/signin?error=${encodeURIComponent(code)}`, origin));

  if (!SUPABASE_CONFIGURED) return fail("setup_required");
  if (searchParams.get("error") || searchParams.get("error_code") || searchParams.get("error_description")) {
    return fail("callback_failed");
  }

  const code = searchParams.get("code");
  const tokenHash = searchParams.get("token_hash");
  const type = searchParams.get("type");
  const hasTokenHash = Boolean(tokenHash && type && OTP_TYPES.has(type));
  if (!code && !hasTokenHash) return fail("callback_failed");

  let response = NextResponse.next({ request });

  const supabase = createServerClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet) {
        cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value));
        response = NextResponse.next({ request });
        cookiesToSet.forEach(({ name, value, options }) => response.cookies.set(name, value, options));
      },
    },
  });

  try {
    if (code) {
      const { error } = await supabase.auth.exchangeCodeForSession(code);
      if (error) return fail("callback_failed");
    } else if (tokenHash && type) {
      const { error } = await supabase.auth.verifyOtp({
        type: type as EmailOtpType,
        token_hash: tokenHash,
      });
      if (error) return fail("callback_failed");
    } else {
      return fail("callback_failed");
    }
  } catch {
    return fail("callback_failed");
  }

  const redirectResponse = NextResponse.redirect(new URL(next, origin));
  response.cookies.getAll().forEach((cookie) => {
    redirectResponse.cookies.set(cookie);
  });
  return redirectResponse;
}
