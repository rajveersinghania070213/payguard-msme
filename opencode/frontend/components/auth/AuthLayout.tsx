import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowLeft, Clock3, FileCheck2, LockKeyhole } from "lucide-react";
import { Logo } from "@/components/Logo";

const PROOF_POINTS = [
  {
    icon: FileCheck2,
    title: "Deterministic 3-way match",
    body: "PO, signed GRN and tax invoice reconciled by 29 pure-Python checks — zero LLM math.",
  },
  {
    icon: Clock3,
    title: "MSMED §15 clock, Day 0 → 45",
    body: "Day 7 / 25 / 38 / 43 nudges drafted early, before the due date slips past.",
  },
  {
    icon: LockKeyhole,
    title: "Strict human-in-the-loop",
    body: "Nothing reaches a buyer until you review, edit and approve every dispatch.",
  },
];

function MobileBrandBar() {
  return (
    <section className="relative overflow-hidden bg-[linear-gradient(145deg,#08282E_0%,#0C353C_42%,#146664_100%)] px-5 pb-7 pt-5 text-white lg:hidden">
      <div className="grain pointer-events-none absolute inset-0" />
      <div className="pg-breathe pointer-events-none absolute -right-14 -top-16 h-[220px] w-[220px] rounded-full bg-champagne/25 blur-[70px]" />
      <div className="relative z-10 flex items-center justify-between gap-3">
        <Logo light />
        <span className="rounded-full border border-white/15 bg-white/[0.07] px-2.5 py-1 font-mono text-[9px] font-semibold uppercase tracking-[0.14em] text-white/75">
          MSME · India
        </span>
      </div>
      <p className="relative z-10 mt-5 font-mono text-[9.5px] font-semibold uppercase tracking-[0.2em] text-champagne">
        Workspace access · secure session
      </p>
      <h1 className="relative z-10 mt-2 max-w-[440px] font-display text-[26px] font-extrabold leading-[1.06] tracking-[-0.035em] sm:text-[32px]">
        Guard every invoice <span className="text-champagne">before Day 45.</span>
      </h1>
      <p className="relative z-10 mt-2.5 max-w-[480px] text-[12px] leading-relaxed text-[#C9DCD9]">
        3-way verification, GRN acceptance tracking and HITL follow-ups for Indian MSME manufacturers.
      </p>
    </section>
  );
}

function DesktopBrandPanel() {
  return (
    <aside className="relative hidden overflow-hidden bg-[linear-gradient(155deg,#08282E_0%,#0C353C_36%,#0E4D4A_72%,#146664_100%)] p-10 text-white lg:flex lg:flex-col xl:p-14">
      <div className="grain pointer-events-none absolute inset-0" />
      <div className="pg-breathe pointer-events-none absolute -left-24 top-[18%] h-[420px] w-[420px] rounded-full bg-[#1B7C78]/40 blur-[110px]" />
      <div className="pointer-events-none absolute -bottom-28 -right-20 h-[430px] w-[430px] rounded-full bg-champagne/25 blur-[120px]" />
      <div
        className="pointer-events-none absolute inset-0 opacity-[0.16]"
        style={{
          backgroundImage:
            "linear-gradient(rgba(255,255,255,0.14) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.14) 1px, transparent 1px)",
          backgroundSize: "56px 56px",
          maskImage: "linear-gradient(to bottom, rgba(0,0,0,0.75), transparent 72%)",
          WebkitMaskImage: "linear-gradient(to bottom, rgba(0,0,0,0.75), transparent 72%)",
        }}
      />
      <div className="pointer-events-none absolute right-[-110px] top-[20%] h-[330px] w-[330px] rounded-full border border-white/10" />
      <div className="pointer-events-none absolute right-[-46px] top-[27%] h-[200px] w-[200px] rounded-full border border-champagne/20" />

      <div className="relative z-10 flex items-center justify-between gap-4">
        <Logo light />
        <span className="rounded-full border border-white/15 bg-white/[0.06] px-3 py-1 font-mono text-[9.5px] font-semibold uppercase tracking-[0.16em] text-white/75">
          MSME Payment Prevention
        </span>
      </div>

      <div className="relative z-10 my-auto max-w-[540px] py-10">
        <p className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.22em] text-champagne">
          Workspace access · India
        </p>
        <h1 className="mt-4 font-display text-[42px] font-extrabold leading-[1.02] tracking-[-0.04em] text-white xl:text-[54px]">
          Guard every invoice{" "}
          <span className="bg-[linear-gradient(92deg,#FFF7E6_0%,#E5C287_56%,#F4D9A8_100%)] bg-clip-text text-transparent">
            before Day 45.
          </span>
        </h1>
        <p className="mt-5 max-w-[470px] text-[14px] leading-relaxed text-[#C9DCD9] xl:text-[15px]">
          One calm command center for 3-way verification, GRN acceptance tracking and evidence-backed
          follow-ups — built for Indian MSME manufacturers.
        </p>

        <ul className="mt-8 space-y-3">
          {PROOF_POINTS.map((point) => (
            <li
              key={point.title}
              className="flex items-start gap-3.5 rounded-2xl border border-white/10 bg-white/[0.055] px-4 py-3.5 backdrop-blur-sm"
            >
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-white/10 text-champagne ring-1 ring-inset ring-white/10">
                <point.icon className="h-4 w-4" strokeWidth={1.75} />
              </span>
              <div className="min-w-0">
                <p className="text-[13px] font-bold text-white">{point.title}</p>
                <p className="mt-0.5 text-[11.5px] leading-relaxed text-[#B7CFCC]">{point.body}</p>
              </div>
            </li>
          ))}
        </ul>
      </div>

      <div className="relative z-10 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-white/10 pt-5 font-mono text-[9.5px] font-semibold uppercase tracking-[0.14em] text-white/50">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-champagne" /> Row-level security
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-[#7FD1B9]" /> Supabase Auth sessions
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-copper" /> Zero paid APIs
        </span>
      </div>
    </aside>
  );
}

export function AuthLayout({
  children,
  footerNote = "© 2026 PayGuard MSME · Protected by Supabase Auth · Zero paid APIs",
}: {
  children: ReactNode;
  footerNote?: string;
}) {
  return (
    <div className="min-h-screen bg-canvas lg:grid lg:grid-cols-[minmax(0,0.94fr)_minmax(0,1.06fr)]">
      <MobileBrandBar />
      <DesktopBrandPanel />

      <div className="relative flex min-h-0 flex-col bg-canvas">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,rgba(20,102,100,0.10),transparent_52%),radial-gradient(ellipse_at_bottom_left,rgba(194,94,50,0.07),transparent_50%)]" />

        <div className="relative z-10 flex items-center justify-between gap-3 px-5 pt-5 sm:px-8 lg:justify-end lg:px-12 xl:px-16">
          <p className="font-mono text-[9.5px] font-semibold uppercase tracking-[0.16em] text-ink-subtle lg:hidden">
            Secure workspace access
          </p>
          <Link
            href="/"
            className="inline-flex items-center gap-1.5 rounded-full border border-border/80 bg-white/70 px-3 py-1.5 text-[11.5px] font-semibold text-ink-muted backdrop-blur transition hover:border-pine/30 hover:text-petrol"
          >
            <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
            Back to homepage
          </Link>
        </div>

        <main className="relative z-10 flex flex-1 items-center justify-center px-4 py-6 sm:px-8 lg:px-10 lg:py-8 xl:px-16">
          <div className="w-full max-w-[472px]">{children}</div>
        </main>

        <footer className="relative z-10 px-5 pb-5 text-center font-mono text-[9.5px] font-medium tracking-[0.04em] text-ink-subtle sm:px-8">
          {footerNote}
        </footer>
      </div>
    </div>
  );
}
