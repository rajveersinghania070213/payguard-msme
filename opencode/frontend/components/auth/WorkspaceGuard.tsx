import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { getSessionUser } from "@/lib/supabase/server";
import { AuthProvider } from "./AuthProvider";

/**
 * Server-side gate for workspace layouts. The proxy already redirects
 * unauthenticated requests with a `next` parameter; this guard is the
 * defense-in-depth check that also loads the verified user for AuthProvider.
 */
export async function WorkspaceGuard({ children }: { children: ReactNode }) {
  const user = await getSessionUser();
  if (!user) redirect("/signin");
  return <AuthProvider user={user}>{children}</AuthProvider>;
}
