import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { toSessionUser, type ProfileRow, type SessionUser } from "@/lib/auth";
import { SUPABASE_ANON_KEY, SUPABASE_CONFIGURED, SUPABASE_URL } from "./config";

/**
 * Cookie-backed Supabase client for Server Components, Route Handlers and
 * Server Actions. Cookie writes from a Server Component throw by design; the
 * proxy refreshes sessions for those requests.
 */
export async function createSupabaseServerClient() {
  if (!SUPABASE_CONFIGURED) return null;
  const cookieStore = await cookies();
  return createServerClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
    cookies: {
      getAll() {
        return cookieStore.getAll();
      },
      setAll(cookiesToSet) {
        try {
          cookiesToSet.forEach(({ name, value, options }) => cookieStore.set(name, value, options));
        } catch {
          // Called from a Server Component — session refresh is handled by proxy.ts.
        }
      },
    },
  });
}

export async function getAuthUser() {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return null;
  try {
    const {
      data: { user },
    } = await supabase.auth.getUser();
    return user ?? null;
  } catch {
    return null;
  }
}

/**
 * Resolve the signed-in user with their PayGuard profile row (RLS-scoped to
 * the current user). Identity always comes from Supabase Auth's getUser(), not
 * from the unverified cookie payload.
 */
export async function getSessionUser(): Promise<SessionUser | null> {
  const supabase = await createSupabaseServerClient();
  if (!supabase) return null;
  try {
    const {
      data: { user },
    } = await supabase.auth.getUser();
    if (!user) return null;

    let profile: ProfileRow | null = null;
    try {
      const { data } = await supabase
        .from("payguard_profiles")
        .select("email, full_name, company_name, role")
        .eq("id", user.id)
        .maybeSingle();
      profile = (data as ProfileRow | null) ?? null;
    } catch {
      // Profile table may not exist yet; auth metadata still yields a usable identity.
    }

    return toSessionUser(user, profile);
  } catch {
    return null;
  }
}
