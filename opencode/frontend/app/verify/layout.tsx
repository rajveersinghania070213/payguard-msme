import type { ReactNode } from "react";
import { WorkspaceGuard } from "@/components/auth/WorkspaceGuard";

export default function VerifyLayout({ children }: { children: ReactNode }) {
  return <WorkspaceGuard>{children}</WorkspaceGuard>;
}
