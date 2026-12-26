"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import {
  Bell,
  CheckCircle2,
  FileText,
  Files,
  GitBranch,
  LayoutDashboard,
  Menu,
  Plus,
  Search,
  Server,
  Settings,
  ShieldCheck,
  TriangleAlert,
  X,
} from "lucide-react";
import { AccountMenu } from "./AccountMenu";
import { useAuth } from "./auth/AuthProvider";
import { Logo } from "./Logo";
import { companyLabel } from "@/lib/auth";

interface NavItem {
  label: string;
  href: string;
  icon: typeof LayoutDashboard;
  match: "dashboard" | "verify" | "approvals";
  badge?: string;
}

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard, match: "dashboard" },
  { label: "Pipeline", href: "/dashboard#pipeline", icon: GitBranch, match: "dashboard" },
  { label: "Invoices", href: "/verify", icon: FileText, match: "verify" },
  { label: "Documents", href: "/verify", icon: Files, match: "verify" },
  { label: "Disputes", href: "/verify", icon: TriangleAlert, match: "verify" },
  { label: "Approvals", href: "/approvals", icon: CheckCircle2, match: "approvals" },
  { label: "Compliance", href: "/dashboard#compliance", icon: ShieldCheck, match: "dashboard" },
  { label: "Local Node", href: "/dashboard#local-node", icon: Server, match: "dashboard" },
  { label: "Settings", href: "/approvals", icon: Settings, match: "approvals" },
];

function routeKind(pathname: string | null): NavItem["match"] {
  if (pathname?.startsWith("/verify")) return "verify";
  if (pathname?.startsWith("/approvals")) return "approvals";
  return "dashboard";
}

function SidebarContent({
  activeLabel,
  company,
  onNavigate,
}: {
  activeLabel: string;
  company: string;
  onNavigate?: () => void;
}) {
  return (
    <div className="flex h-full flex-col bg-petrol text-white">
      <div className="flex h-16 items-center px-5">
        <Logo light href="/" />
      </div>
      <nav className="mt-3 flex-1 space-y-1 px-3" aria-label="Workspace navigation">
        {NAV_ITEMS.map((item) => {
          const active = item.label === activeLabel;
          return (
            <Link
              key={item.label}
              href={item.href}
              onClick={onNavigate}
              className={`group relative flex items-center gap-3 rounded-lg px-3 py-2.5 text-[13px] font-medium transition-colors ${
                active ? "text-white" : "text-[#A9C4C5] hover:bg-white/[0.06] hover:text-white"
              }`}
            >
              {active && (
                <motion.span
                  layoutId="activeNav"
                  className="absolute inset-0 rounded-lg bg-[#1B6664]"
                  transition={{ type: "spring", stiffness: 420, damping: 34 }}
                />
              )}
              {active && (
                <span className="absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-copper" />
              )}
              <item.icon
                className={`relative z-10 h-[17px] w-[17px] ${active ? "text-champagne" : "text-[#8FB0B2] group-hover:text-white"}`}
                strokeWidth={1.75}
              />
              <span className="relative z-10">{item.label}</span>
              {item.label === "Approvals" && (
                <span className="relative z-10 ml-auto rounded-full bg-copper/90 px-1.5 py-0.5 font-mono text-[10px] font-semibold tabular-nums text-white">
                  HITL
                </span>
              )}
            </Link>
          );
        })}
      </nav>
      <div className="m-3 rounded-xl border border-white/10 bg-white/[0.05] p-3.5">
        <div className="flex items-center gap-2">
          <span className="relative flex h-2 w-2 text-[#7FD1B9]">
            <span className="pg-pulse-dot absolute inset-0 rounded-full bg-[#7FD1B9]" />
          </span>
          <p className="truncate text-[12.5px] font-semibold text-white" title={company}>
            {company}
          </p>
        </div>
        <p className="mt-1.5 flex items-center gap-1.5 font-mono text-[10.5px] tabular-nums tracking-wide text-[#9DB8BA]">
          Private workspace <span className="text-[#7FD1B9]">·</span> isolated data
        </p>
      </div>
    </div>
  );
}

export function AppShell({
  activeNav = "Dashboard",
  breadcrumb,
  search = "",
  onSearchChange,
  children,
}: {
  activeNav?: string;
  breadcrumb?: string;
  search?: string;
  onSearchChange?: (value: string) => void;
  children: ReactNode;
}) {
  const pathname = usePathname();
  const { user } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);
  const workspaceName = companyLabel(user);
  const resolvedBreadcrumb = breadcrumb ?? `${workspaceName} / Prevention Pipeline`;

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        searchRef.current?.focus();
      }
      if (e.key === "Escape") setMobileOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Close the mobile drawer on route change
  useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  return (
    <div className="min-h-screen bg-canvas">
      {/* Fixed desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[228px] lg:block">
        <SidebarContent activeLabel={activeNav} company={workspaceName} />
      </aside>

      {/* Mobile drawer */}
      <AnimatePresence>
        {mobileOpen && (
          <>
            <motion.div
              className="fixed inset-0 z-40 bg-petrol/45 backdrop-blur-[2px] lg:hidden"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setMobileOpen(false)}
            />
            <motion.aside
              className="fixed inset-y-0 left-0 z-50 w-[252px] lg:hidden"
              initial={{ x: -270 }}
              animate={{ x: 0 }}
              exit={{ x: -270 }}
              transition={{ type: "spring", stiffness: 380, damping: 36 }}
            >
              <SidebarContent
                activeLabel={activeNav}
                company={workspaceName}
                onNavigate={() => setMobileOpen(false)}
              />
              <button
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation"
                className="absolute right-3 top-4 rounded-lg p-2 text-white/70 hover:bg-white/10 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </motion.aside>
          </>
        )}
      </AnimatePresence>

      <div className="lg:pl-[228px]">
        {/* White top bar */}
        <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-border bg-surface/95 px-4 backdrop-blur-md sm:px-6">
          <button
            onClick={() => setMobileOpen(true)}
            className="rounded-lg border border-border p-2 text-ink-muted transition hover:bg-canvas lg:hidden"
            aria-label="Open navigation"
          >
            <Menu className="h-4 w-4" />
          </button>
          <p className="hidden min-w-0 truncate text-[12.5px] font-medium text-ink-subtle md:block">
            {resolvedBreadcrumb}
          </p>
          <div className="ml-auto flex items-center gap-2.5">
            <div className="relative hidden w-[220px] items-center sm:flex lg:w-[260px]">
              <Search className="pointer-events-none absolute left-3 h-3.5 w-3.5 text-ink-subtle" strokeWidth={1.75} />
              <input
                ref={searchRef}
                value={search}
                onChange={(e) => onSearchChange?.(e.target.value)}
                placeholder="Search invoices, buyers, GRN…"
                className="h-9 w-full rounded-lg border border-border bg-canvas/70 pl-8 pr-12 text-[12.5px] text-ink outline-none transition placeholder:text-ink-subtle focus:border-pine/40 focus:bg-white focus:ring-2 focus:ring-pine/10"
                aria-label="Search prevention pipeline"
              />
              <kbd className="pointer-events-none absolute right-2 rounded border border-border bg-white px-1.5 py-0.5 font-mono text-[10px] text-ink-subtle">
                ⌘K
              </kbd>
            </div>
            <button
              className="relative rounded-lg border border-border bg-white p-2 text-ink-muted transition hover:border-pine/30 hover:text-pine"
              aria-label="Notifications"
            >
              <Bell className="h-4 w-4" strokeWidth={1.75} />
              <span className="absolute right-1.5 top-1.5 h-1.5 w-1.5 rounded-full bg-copper" />
            </button>
            <AccountMenu tone="light" />
            <Link
              href="/verify"
              className="hidden h-9 items-center gap-1.5 rounded-lg bg-copper px-3.5 text-[12.5px] font-semibold text-white shadow-sm transition hover:bg-[#AB4E28] sm:inline-flex"
            >
              <Plus className="h-4 w-4" strokeWidth={2} />
              Ingest documents
            </Link>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1440px] px-4 pb-16 pt-6 sm:px-6">{children}</main>
      </div>
    </div>
  );
}

export { routeKind };
