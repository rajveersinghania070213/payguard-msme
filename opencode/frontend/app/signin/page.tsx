import type { Metadata } from "next";
import { SignInView } from "@/components/auth/SignInView";
import { safeNextPath } from "@/lib/auth";
import {
  DEMO_EMAIL,
  DEMO_ENABLED,
  DEMO_PASSWORD,
  SUPABASE_CONFIGURED,
} from "@/lib/supabase/config";

export const metadata: Metadata = {
  title: "Sign in · PayGuard MSME",
  description:
    "Sign in to the PayGuard MSME payment prevention workspace — pre-due-date invoice verification, GRN tracking and human-in-the-loop follow-ups.",
};

type SearchParams = Record<string, string | string[] | undefined>;

function first(value: string | string[] | undefined): string {
  return Array.isArray(value) ? (value[0] ?? "") : (value ?? "");
}

export default async function SignInPage({
  searchParams,
}: {
  searchParams: Promise<SearchParams>;
}) {
  const params = await searchParams;
  const nextPath = safeNextPath(first(params.next), "/dashboard");
  const initialMode = first(params.mode) === "signup" ? "signup" : "signin";
  const errorCode = first(params.error);

  return (
    <SignInView
      configured={SUPABASE_CONFIGURED}
      initialMode={initialMode}
      nextPath={nextPath}
      initialError={SUPABASE_CONFIGURED ? errorCode : ""}
      demoEmail={DEMO_ENABLED ? DEMO_EMAIL : ""}
      demoPassword={DEMO_ENABLED ? DEMO_PASSWORD : ""}
    />
  );
}
