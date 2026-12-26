// Isomorphic Supabase configuration for the PayGuard MSME frontend.
// Direct process.env.NEXT_PUBLIC_* references are required so Next.js can inline
// them into the browser bundle.

export const SUPABASE_URL = (process.env.NEXT_PUBLIC_SUPABASE_URL || "").trim().replace(/\/+$/, "");
export const SUPABASE_ANON_KEY = (process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "").trim();
export const SUPABASE_CONFIGURED = Boolean(SUPABASE_URL && SUPABASE_ANON_KEY);

export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000").replace(/\/+$/, "");

export const DEMO_EMAIL = (process.env.NEXT_PUBLIC_DEMO_EMAIL || "").trim().toLowerCase();
export const DEMO_PASSWORD = process.env.NEXT_PUBLIC_DEMO_PASSWORD || "";
export const DEMO_ENABLED = Boolean(SUPABASE_CONFIGURED && DEMO_EMAIL && DEMO_PASSWORD);
