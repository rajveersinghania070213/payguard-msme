import type { NextRequest } from "next/server";
import { updateSession } from "@/lib/supabase/proxy";

export async function proxy(request: NextRequest) {
  return updateSession(request);
}

export const config = {
  // Only routes that need a session check run through the proxy. The public
  // landing page and static assets stay fast and never block on Supabase Auth.
  matcher: [
    "/dashboard/:path*",
    "/verify/:path*",
    "/approvals/:path*",
    "/signin",
  ],
};
