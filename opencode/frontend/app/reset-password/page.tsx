import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { ResetPasswordView } from "@/components/auth/ResetPasswordView";
import { SUPABASE_CONFIGURED } from "@/lib/supabase/config";
import { getSessionUser } from "@/lib/supabase/server";

export const metadata: Metadata = {
  title: "Reset password · PayGuard MSME",
  description: "Choose a new password for your PayGuard MSME workspace account.",
};

export default async function ResetPasswordPage() {
  if (!SUPABASE_CONFIGURED) {
    redirect("/signin");
  }

  const user = await getSessionUser();
  if (!user) {
    redirect("/signin?error=reset_session");
  }

  return <ResetPasswordView email={user.email} name={user.name} />;
}
