"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useRouter } from "next/navigation";
import { UNAUTHORIZED_EVENT } from "@/lib/api";
import type { SessionUser } from "@/lib/auth";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

interface AuthContextValue {
  /** Server-verified Supabase user mapped to the workspace identity shape. */
  user: SessionUser;
  signingOut: boolean;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({
  user: initialUser,
  children,
}: {
  user: SessionUser;
  children: ReactNode;
}) {
  const router = useRouter();
  const [user, setUser] = useState<SessionUser>(initialUser);
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    setUser(initialUser);
  }, [initialUser]);

  // If the session is revoked in another tab, drop back to the sign-in screen.
  useEffect(() => {
    const supabase = getSupabaseBrowserClient();
    if (!supabase) return;
    const { data } = supabase.auth.onAuthStateChange((event) => {
      if (event === "SIGNED_OUT") {
        router.replace("/signin");
        router.refresh();
      }
    });
    return () => data.subscription.unsubscribe();
  }, [router]);

  // A protected API call returned 401 (expired/revoked token): clear the stale local session and
  // send the user back to sign in instead of leaving them on a broken workspace screen.
  useEffect(() => {
    async function onUnauthorized() {
      try {
        const supabase = getSupabaseBrowserClient();
        if (supabase) await supabase.auth.signOut({ scope: "local" });
      } catch {
        /* best effort — the redirect below is what matters */
      }
      router.replace("/signin");
      router.refresh();
    }
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, [router]);

  const signOut = useCallback(async () => {
    setSigningOut(true);
    try {
      const supabase = getSupabaseBrowserClient();
      if (supabase) {
        const { error } = await supabase.auth.signOut();
        if (error) throw error;
      }
      router.replace("/signin");
      router.refresh();
    } finally {
      setSigningOut(false);
    }
  }, [router]);

  const value = useMemo<AuthContextValue>(
    () => ({ user, signingOut, signOut }),
    [user, signingOut, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within <AuthProvider>.");
  }
  return context;
}
