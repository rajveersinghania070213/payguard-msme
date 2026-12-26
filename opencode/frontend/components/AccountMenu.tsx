"use client";

import { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  ArrowUpRight,
  Building2,
  ChevronDown,
  FileCheck2,
  Inbox,
  LayoutDashboard,
  Loader2,
  LogOut,
} from "lucide-react";
import { companyLabel, friendlyAuthError, roleLabel } from "@/lib/auth";
import { useAuth } from "./auth/AuthProvider";

const QUICK_LINKS = [
  { href: "/dashboard", label: "Prevention dashboard", icon: LayoutDashboard },
  { href: "/verify", label: "3-way verification", icon: FileCheck2 },
  { href: "/approvals", label: "Approval workbench", icon: Inbox },
];

function isActivePath(pathname: string | null, href: string): boolean {
  if (!pathname) return false;
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function AccountMenu({
  tone = "dark",
  showLabel = false,
}: {
  tone?: "light" | "dark";
  showLabel?: boolean;
}) {
  const { user, signingOut, signOut } = useAuth();
  const pathname = usePathname();
  const reduce = useReducedMotion();
  const menuId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [menuError, setMenuError] = useState<string | null>(null);

  // Close on route change.
  useEffect(() => {
    setOpen(false);
  }, [pathname]);

  // Close on outside pointer or Escape, and restore focus to the trigger.
  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: PointerEvent) {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        setMenuError(null);
        buttonRef.current?.focus();
      }
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  async function handleSignOut() {
    if (signingOut) return;
    setMenuError(null);
    try {
      await signOut();
    } catch (err) {
      setMenuError(friendlyAuthError(err));
    }
  }

  const triggerTone =
    tone === "dark"
      ? "border border-white/10 bg-white/[0.07] pl-0.5 pr-1.5 text-white hover:bg-white/[0.13]"
      : "border border-border/80 bg-white pl-0.5 pr-1.5 text-petrol shadow-sm hover:border-pine/30 hover:bg-canvas";
  const avatarTone =
    tone === "dark"
      ? "bg-white/10 text-champagne ring-1 ring-inset ring-white/15"
      : "bg-pine-soft text-pine ring-1 ring-inset ring-pine/20";
  const chevronTone = tone === "dark" ? "text-white/60" : "text-ink-subtle";
  const labelTone = tone === "dark" ? "text-white/90" : "text-petrol";

  return (
    <div ref={rootRef} className="relative">
      <button
        ref={buttonRef}
        type="button"
        onClick={() => {
          setOpen((value) => !value);
          setMenuError(null);
        }}
        aria-haspopup="true"
        aria-expanded={open}
        aria-controls={menuId}
        aria-label={`Account menu — ${user.name} (${user.email})`}
        className={`inline-flex h-9 items-center gap-1.5 rounded-full transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-champagne ${triggerTone}`}
      >
        <span
          className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full font-mono text-[10.5px] font-bold tracking-[0.02em] ${avatarTone}`}
        >
          {user.initials}
        </span>
        {showLabel ? (
          <span className={`hidden max-w-[150px] truncate text-[12px] font-semibold lg:inline ${labelTone}`}>
            {companyLabel(user)}
          </span>
        ) : null}
        <ChevronDown
          className={`h-3.5 w-3.5 shrink-0 transition-transform duration-200 ${open ? "rotate-180" : ""} ${chevronTone}`}
          strokeWidth={2}
          aria-hidden="true"
        />
      </button>

      <AnimatePresence>
        {open ? (
          <motion.div
            id={menuId}
            initial={reduce ? false : { opacity: 0, y: -6, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reduce ? { opacity: 0 } : { opacity: 0, y: -4, scale: 0.98 }}
            transition={{ duration: reduce ? 0 : 0.16, ease: [0.22, 1, 0.36, 1] }}
            className="absolute right-0 top-[calc(100%+10px)] z-50 w-[292px] origin-top-right overflow-hidden rounded-2xl border border-border bg-surface text-ink shadow-float"
          >
            <div className="relative overflow-hidden bg-[linear-gradient(135deg,#0C353C_0%,#0F4A4E_56%,#146664_100%)] px-4 pb-4 pt-4 text-white">
              <div className="grain pointer-events-none absolute inset-0" />
              <div className="relative z-10 flex items-start gap-3">
                <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-white/10 font-mono text-[13px] font-bold text-champagne ring-1 ring-inset ring-white/15">
                  {user.initials}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[14px] font-bold leading-tight text-white">{user.name}</p>
                  <p className="mt-1 truncate text-[11px] text-white/65">{user.email}</p>
                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                    <span className="rounded-full bg-champagne/15 px-2 py-0.5 font-mono text-[9px] font-bold uppercase tracking-[0.12em] text-champagne ring-1 ring-inset ring-champagne/25">
                      {roleLabel(user.role)}
                    </span>
                    <span className="inline-flex min-w-0 max-w-full items-center gap-1 rounded-full bg-white/10 px-2 py-0.5 text-[10px] font-semibold text-white/80">
                      <Building2 className="h-3 w-3 shrink-0 text-champagne/80" strokeWidth={1.75} />
                      <span className="truncate">{companyLabel(user)}</span>
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div className="p-2">
              <p className="px-2.5 pb-1 pt-1.5 font-mono text-[9px] font-semibold uppercase tracking-[0.16em] text-ink-subtle">
                Workspace
              </p>
              {QUICK_LINKS.map((item) => {
                const active = isActivePath(pathname, item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setOpen(false)}
                    className={`group flex items-center gap-2.5 rounded-xl px-2.5 py-2 text-[12.5px] font-semibold transition ${
                      active ? "bg-pine-soft text-petrol" : "text-ink-muted hover:bg-canvas hover:text-petrol"
                    }`}
                  >
                    <item.icon
                      className={`h-4 w-4 shrink-0 ${active ? "text-pine" : "text-ink-subtle group-hover:text-pine"}`}
                      strokeWidth={1.75}
                    />
                    <span className="truncate">{item.label}</span>
                    <ArrowUpRight
                      className={`ml-auto h-3.5 w-3.5 shrink-0 transition ${active ? "text-pine opacity-70" : "text-ink-subtle opacity-0 group-hover:opacity-70"}`}
                      strokeWidth={1.75}
                    />
                  </Link>
                );
              })}

              <div className="my-1.5 border-t border-border" />

              {menuError ? (
                <p
                  role="alert"
                  className="mx-1 mb-1.5 rounded-lg bg-brick-soft px-2.5 py-2 text-[11px] leading-snug text-brick"
                >
                  {menuError}
                </p>
              ) : null}

              <button
                type="button"
                onClick={handleSignOut}
                disabled={signingOut}
                className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[12.5px] font-bold text-brick transition hover:bg-brick-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brick/25 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {signingOut ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <LogOut className="h-4 w-4" strokeWidth={1.9} />
                )}
                {signingOut ? "Signing out…" : "Sign out"}
                <span className="ml-auto font-mono text-[9px] font-semibold uppercase tracking-[0.1em] text-ink-subtle">
                  Supabase
                </span>
              </button>
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  );
}
