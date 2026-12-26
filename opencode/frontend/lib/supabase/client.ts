"use client";

import { createBrowserClient } from "@supabase/ssr";
import type { SupabaseClient } from "@supabase/supabase-js";
import { SUPABASE_ANON_KEY, SUPABASE_CONFIGURED, SUPABASE_URL } from "./config";

let browserClient: SupabaseClient | null = null;

/** Cookie-backed Supabase client for Client Components. Returns null when unconfigured. */
export function getSupabaseBrowserClient(): SupabaseClient | null {
  if (!SUPABASE_CONFIGURED) return null;
  if (!browserClient) {
    browserClient = createBrowserClient(SUPABASE_URL, SUPABASE_ANON_KEY);
  }
  return browserClient;
}
