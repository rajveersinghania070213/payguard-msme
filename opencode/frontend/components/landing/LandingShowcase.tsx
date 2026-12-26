"use client";

import { useRef, type PointerEvent as ReactPointerEvent } from "react";
import Link from "next/link";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import Lenis from "lenis";
import {
  ArrowRight,
  ArrowUpRight,
  BadgeCheck,
  Check,
  CheckCircle2,
  FileCheck2,
  FileText,
  Landmark,
  Mail,
  Play,
  ScanLine,
  ShieldCheck,
  Sparkles,
  Truck,
  Upload,
} from "lucide-react";
import { Logo, ShieldMark } from "@/components/Logo";

const NAV_LINKS = [
  { label: "Product", href: "#product" },
  { label: "3-Way Match", href: "#match" },
  { label: "Compliance", href: "#compliance" },
  { label: "Pricing", href: "#pricing" },
];

const ECOSYSTEM = ["Tally Prime", "Zoho Books", "RXIL", "M1xchange", "Invoicemart", "MSME ODR"];

const PROBLEMS = [
  {
    figure: "₹7.34 Lakh Cr",
    title: "Delayed MSME receivables",
    body: "Working capital sits locked with corporate buyers while suppliers wait past agreed credit windows.",
  },
  {
    figure: "31.8%",
    title: "Samadhaan claims rejected",
    body: "Most claims fail on missing proof — unsigned GRNs, unmatched POs, silent plant-level disputes.",
  },
  {
    figure: "Day 45+",
    title: "Silent disputes discovered too late",
    body: "Quality holds and short-receipt notes surface after the MSMED §15 clock has already run out.",
  },
];

const SOLUTIONS = [
  {
    icon: ScanLine,
    bar: "bg-pine",
    tint: "bg-pine-soft text-pine",
    kicker: "01 · Verify before submit",
    title: "3-Way Match",
    body: "PO, signed GRN challan, e-way bill and tax invoice reconciled by 29 deterministic Python checks.",
    points: ["GSTIN checksum & GST split", "Qty / HSN / rate reconciliation"],
  },
  {
    icon: Truck,
    bar: "bg-steel",
    tint: "bg-steel-soft text-steel",
    kicker: "02 · Track acceptance",
    title: "GRN & AP Tracker",
    body: "Day 0 → 45 MSMED §15 clock anchored on acceptance, with Day 7 / 25 / 38 / 43 milestones.",
    points: ["Written-agreement 45-day cap", "§43B(h) exposure grading"],
  },
  {
    icon: ShieldCheck,
    bar: "bg-copper",
    tint: "bg-copper-soft text-copper",
    kicker: "03 · Escalate with proof",
    title: "HITL Follow-Ups",
    body: "Evidence-backed drafts queued for one-tap human approval — email via SMTP or a free wa.me link.",
    points: ["Strict human-in-the-loop", "§16 compound interest math"],
  },
];

const LOOPS = [
  {
    n: "01",
    icon: Upload,
    accent: "bg-pine",
    tag: "bg-pine-soft text-pine",
    title: "Tally & Telegram Ingestion",
    body: "Drop Tally Prime XML, CSV sales registers, PO / GRN PDFs or Telegram photos into one local inbox.",
    meta: "Tally XML · CSV watcher · Bot API",
  },
  {
    n: "02",
    icon: ScanLine,
    accent: "bg-steel",
    tag: "bg-steel-soft text-steel",
    title: "Local OCR & 3-Way Match",
    body: "RapidOCR runs on-device, then 29 deterministic checks fire before any model is even consulted.",
    meta: "RapidOCR ONNX · ₹0 per page",
  },
  {
    n: "03",
    icon: Mail,
    accent: "bg-pine",
    tag: "bg-pine-soft text-pine",
    title: "IMAP Acceptance Tracking",
    body: "Buyer AP replies get triaged into GRN booking, payment-run dates or early dispute signals.",
    meta: "Free app-password IMAP · 15 min poll",
  },
  {
    n: "04",
    icon: ShieldCheck,
    accent: "bg-copper",
    tag: "bg-copper-soft text-copper",
    title: "Day 7/25/38/43 HITL Engine",
    body: "APScheduler drafts milestone nudges as PENDING_APPROVAL — nothing leaves until you approve it.",
    meta: "APScheduler · Strict HITL gate",
  },
  {
    n: "05",
    icon: FileText,
    accent: "bg-steel",
    tag: "bg-steel-soft text-steel",
    title: "TReDS & MSME ODR Dossier",
    body: "One-click ReportLab Evidence Pack with §43B(h) exposure, timeline and §16 interest workings.",
    meta: "PDF dossier · Zero-cost stack",
  },
];

function HeroDocCard({
  icon: Icon,
  label,
  refNo,
  sub,
  amount,
  chip,
  chipTone,
}: {
  icon: typeof FileText;
  label: string;
  refNo: string;
  sub: string;
  amount: string;
  chip: string;
  chipTone: "pine" | "copper" | "steel";
}) {
  const chipClass =
    chipTone === "pine"
      ? "bg-pine-soft text-pine"
      : chipTone === "copper"
        ? "bg-copper-soft text-copper"
        : "bg-steel-soft text-steel";
  return (
    <div className="pg-float">
      <div className="hero-card-3d rounded-2xl border border-white/60 bg-white/95 p-3.5 shadow-float backdrop-blur">
        <div className="flex items-center gap-2">
          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-petrol text-champagne">
            <Icon className="h-3.5 w-3.5" strokeWidth={1.75} />
          </span>
          <span className="text-[10px] font-bold uppercase tracking-[0.12em] text-ink-subtle">{label}</span>
          <BadgeCheck className="ml-auto h-4 w-4 text-pine" strokeWidth={1.75} />
        </div>
        <p className="mt-2.5 font-mono text-[13px] font-semibold tabular-nums text-petrol">{refNo}</p>
        <p className="mt-0.5 text-[10.5px] text-ink-muted">{sub}</p>
        <div className="mt-2.5 flex items-center justify-between gap-2 border-t border-border/80 pt-2.5">
          <span className="font-mono text-[12px] font-semibold tabular-nums text-ink">{amount}</span>
          <span className={`rounded-full px-2 py-0.5 text-[9.5px] font-bold ${chipClass}`}>{chip}</span>
        </div>
      </div>
    </div>
  );
}

function StatusPill({ label, tone }: { label: string; tone: "gold" | "pine" | "white" }) {
  const cls =
    tone === "gold"
      ? "border-champagne/50 bg-champagne/15 text-champagne"
      : tone === "pine"
        ? "border-[#7FD1B9]/40 bg-[#0E4D4A]/70 text-[#C9F2E6]"
        : "border-white/30 bg-white/10 text-white";
  return (
    <span
      className={`hero-status-pill inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[11px] font-semibold backdrop-blur-md ${cls}`}
    >
      <Check className="h-3 w-3" strokeWidth={2.5} />
      {label}
    </span>
  );
}

function MagneticCta() {
  const ref = useRef<HTMLAnchorElement>(null);

  function onMove(e: ReactPointerEvent<HTMLAnchorElement>) {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const dx = (e.clientX - (r.left + r.width / 2)) * 0.22;
    const dy = (e.clientY - (r.top + r.height / 2)) * 0.3;
    el.style.transform = `translate3d(${dx.toFixed(1)}px, ${dy.toFixed(1)}px, 0)`;
  }
  function onLeave() {
    const el = ref.current;
    if (el) el.style.transform = "translate3d(0, 0, 0)";
  }

  return (
    <Link
      ref={ref}
      href="/signin?mode=signup"
      onPointerMove={onMove}
      onPointerLeave={onLeave}
      className="group inline-flex items-center gap-2.5 rounded-xl bg-copper px-6 py-3.5 text-[14px] font-bold text-white shadow-copper transition-[background-color,transform] duration-200 ease-out hover:bg-[#D06B3C] will-change-transform"
    >
      Start your free pilot
      <ArrowRight className="h-4 w-4 transition-transform duration-200 group-hover:translate-x-0.5" strokeWidth={2} />
    </Link>
  );
}

export function LandingShowcase() {
  const rootRef = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      gsap.registerPlugin(ScrollTrigger, useGSAP);
      const mm = gsap.matchMedia();

      mm.add("(prefers-reduced-motion: no-preference)", () => {
        /* ── Smooth scroll (Lenis + GSAP ticker), cleaned up on unmount ── */
        const lenis = new Lenis({ duration: 1.05, smoothWheel: true, wheelMultiplier: 0.95 });
        lenis.on("scroll", ScrollTrigger.update);
        const onTick = (time: number) => lenis.raf(time * 1000);
        gsap.ticker.add(onTick);
        gsap.ticker.lagSmoothing(0);

        /* ── Scene 1: Floating hero → convergence ─────────────────── */
        const heroCards = gsap.utils.toArray<HTMLElement>(".hero-card-3d", rootRef.current!);
        const heroPills = gsap.utils.toArray<HTMLElement>(".hero-status-pill", rootRef.current!);
        heroCards.forEach((card, i) => {
          gsap.set(card, {
            transformPerspective: 1000,
            rotateX: 15,
            rotateY: i === 1 ? -20 : -13,
            rotateZ: i === 0 ? -3 : i === 1 ? 2.5 : -1.5,
          });
        });
        gsap.set(".hero-bob", { y: (i) => (i % 2 === 0 ? -6 : 8) });

        const heroTl = gsap.timeline({
          defaults: { ease: "none" },
          scrollTrigger: {
            trigger: ".hero-section",
            start: "top top",
            end: () => `+=${window.innerHeight * 1.8}`,
            scrub: 1,
            pin: ".hero-pin",
            anticipatePin: 1,
            invalidateOnRefresh: true,
          },
        });
        heroTl
          .to(".hero-copy", { y: -84, scale: 0.88, opacity: 0, filter: "blur(10px)", duration: 0.62 }, 0)
          .to(".hero-horizon", { xPercent: -12, scale: 1.12, duration: 1 }, 0)
          .to(
            heroCards,
            {
              rotateX: 0,
              rotateY: 0,
              rotateZ: 0,
              x: (i: number) => [48, -54, 60][i] ?? 0,
              y: (i: number) => [66, 24, -86][i] ?? 0,
              scale: 0.92,
              duration: 0.72,
            },
            0.08,
          )
          .to(".hero-bob", { y: 0, duration: 0.72 }, 0.08)
          .fromTo(
            heroPills,
            { opacity: 0, y: 16, scale: 0.88 },
            { opacity: 1, y: 0, scale: 1, stagger: 0.07, duration: 0.22, ease: "back.out(1.8)" },
            0.46,
          )
          .to(".hero-dial", { scale: 1.08, duration: 0.3, ease: "power2.out" }, 0.4)
          .to(".hero-dial", { scale: 1, duration: 0.24, ease: "power2.inOut" }, 0.72)
          .to(".hero-paths", { opacity: 0.95, duration: 0.4 }, 0.3);

        /* ── Scene 2: Vanishing problems → materializing solution deck ── */
        const problems = gsap.utils.toArray<HTMLElement>(".deck-problem", rootRef.current!);
        const solutions = gsap.utils.toArray<HTMLElement>(".deck-solution", rootRef.current!);
        problems.forEach((p, i) => {
          gsap.set(p, {
            transformPerspective: 1000,
            y: (i - 1) * 22,
            rotateZ: i === 0 ? -3 : i === 1 ? 0 : 3,
            zIndex: problems.length - i,
          });
        });
        gsap.set(solutions, { y: 130, rotateX: 18, opacity: 0, transformPerspective: 1000 });

        const deckTl = gsap.timeline({
          defaults: { ease: "none" },
          scrollTrigger: {
            trigger: ".deck-section",
            start: "top top",
            end: () => `+=${window.innerHeight * 2.2}`,
            scrub: 1,
            pin: ".deck-pin",
            anticipatePin: 1,
            invalidateOnRefresh: true,
          },
        });
        problems.forEach((p, i) => {
          deckTl.to(
            p,
            { z: -220, scale: 0.75, opacity: 0, filter: "blur(8px)", y: -110, duration: 0.3, ease: "power1.in" },
            0.06 + i * 0.16,
          );
        });
        deckTl
          .fromTo(
            solutions,
            { y: 130, rotateX: 18, opacity: 0 },
            { y: 0, rotateX: 0, opacity: 1, stagger: 0.1, duration: 0.32, ease: "power2.out" },
            0.5,
          )
          .fromTo(".solution-glow", { opacity: 0 }, { opacity: 1, duration: 0.2 }, 0.62);

        /* ── Scene 3: Zoom portal + scan sweep ────────────────────── */
        const invoiceDoc = rootRef.current?.querySelector<HTMLElement>(".portal-invoice") ?? null;
        const scan = rootRef.current?.querySelector<HTMLElement>(".portal-scan") ?? null;
        const scanBoxes = gsap.utils.toArray<HTMLElement>(".portal-box", rootRef.current!);
        gsap.set(".portal-frame", { transformPerspective: 1400, rotateX: 14, scale: 0.76, y: 12 });
        gsap.set(scanBoxes, { opacity: 0, scale: 0.55 });
        if (scan) gsap.set(scan, { y: 6, opacity: 0 });
        gsap.set(".portal-shortfall-fill", { scaleX: 0, transformOrigin: "left center" });
        gsap.set(".portal-callout", { opacity: 0, y: 10 });

        const portalTl = gsap.timeline({
          defaults: { ease: "none" },
          scrollTrigger: {
            trigger: ".portal-section",
            start: "top top",
            end: () => `+=${window.innerHeight * 1.6}`,
            scrub: 1,
            pin: ".portal-pin",
            anticipatePin: 1,
            invalidateOnRefresh: true,
          },
        });
        portalTl
          .to(".portal-frame", { rotateX: 0, scale: 1, y: 0, duration: 0.42, ease: "power2.out" }, 0)
          .fromTo(
            scanBoxes,
            { opacity: 0, scale: 0.55 },
            { opacity: 1, scale: 1, stagger: 0.1, duration: 0.16, ease: "back.out(2)" },
            0.3,
          )
          .to(".portal-shortfall-fill", { scaleX: 1, duration: 0.3, ease: "power2.out" }, 0.4)
          .to(".portal-callout", { opacity: 1, y: 0, duration: 0.18, ease: "power2.out" }, 0.58)
          .to(".portal-zoomchip", { scale: 1.06, duration: 0.15, yoyo: true, repeat: 1 }, 0.56);
        if (scan) {
          portalTl
            .to(scan, { opacity: 1, duration: 0.04 }, 0.2)
            .to(
              scan,
              {
                y: () => Math.max(220, (invoiceDoc?.offsetHeight ?? 320) * 0.9),
                duration: 0.4,
              },
              0.22,
            )
            .to(scan, { opacity: 0, duration: 0.06 }, 0.64);
        }

        /* ── Scene 4: Horizontal automation pipeline ───────────────── */
        const getDistance = () => {
          const track = rootRef.current?.querySelector<HTMLElement>(".pipeline-track");
          if (!track) return 0;
          return Math.max(0, track.scrollWidth - window.innerWidth);
        };
        const pipeTl = gsap.timeline({
          defaults: { ease: "none" },
          scrollTrigger: {
            trigger: ".pipeline-section",
            start: "top top",
            end: () => `+=${window.innerHeight * 2}`,
            scrub: 1,
            pin: ".pipeline-pin",
            anticipatePin: 1,
            invalidateOnRefresh: true,
          },
        });
        pipeTl
          .to(".pipeline-track", { x: () => -getDistance() }, 0)
          .fromTo(".pipeline-line-draw", { strokeDashoffset: 0 }, { strokeDashoffset: -720 }, 0)
          .fromTo(".pipeline-card", { opacity: 0.55, scale: 0.97 }, { opacity: 1, scale: 1, stagger: 0.08, duration: 0.3 }, 0);

        return () => {
          gsap.ticker.remove(onTick);
          lenis.destroy();
        };
      });

      return () => mm.revert();
    },
    { scope: rootRef },
  );

  return (
    <div ref={rootRef} className="pg-landing relative min-h-screen bg-canvas text-ink">
      {/* ── Top navigation ─────────────────────────────────────────── */}
      <header className="relative z-50 flex h-16 items-center justify-between border-b border-border bg-white px-5 sm:px-9">
        <Logo />
        <nav className="hidden items-center gap-8 md:flex" aria-label="Landing navigation">
          {NAV_LINKS.map((l) => (
            <a
              key={l.label}
              href={l.href}
              className="text-[13px] font-semibold text-ink-muted transition-colors hover:text-petrol"
            >
              {l.label}
            </a>
          ))}
        </nav>
        <div className="flex items-center gap-4">
          <Link href="/signin" className="hidden text-[13px] font-semibold text-petrol transition hover:text-pine sm:block">
            Sign in
          </Link>
          <Link
            href="/signin?mode=signup"
            className="inline-flex h-9 items-center rounded-lg bg-petrol px-4 text-[13px] font-semibold text-white transition hover:bg-pine-dark"
          >
            Start pilot
          </Link>
        </div>
      </header>

      {/* ── Scene 1: Anti-gravity floating hero ────────────────────── */}
      <section id="product" className="hero-section relative bg-canvas">
        <div className="hero-pin relative h-screen min-h-[560px] overflow-hidden border-b border-border/70">
          <div className="hero-horizon absolute inset-0">
            <div className="absolute inset-0 bg-[linear-gradient(128deg,#0C353C_0%,#0E474C_30%,#146664_62%,#C9B078_86%,#E5C287_100%)]" />
            <div className="pg-breathe absolute -left-24 top-16 h-[420px] w-[420px] rounded-full bg-[#1B7C78]/45 blur-[110px]" />
            <div className="absolute -bottom-24 right-[-6%] h-[460px] w-[460px] rounded-full bg-[#E5C287]/55 blur-[120px]" />
            <div className="absolute left-[38%] top-[8%] h-[260px] w-[260px] rounded-full bg-[#0A2E34]/50 blur-[90px]" />
          </div>
          <div className="grain pointer-events-none absolute inset-0" />

          <div className="relative z-10 mx-auto grid h-full max-w-[1300px] grid-cols-1 items-center gap-6 px-5 pb-10 pt-8 sm:px-9 lg:grid-cols-[1.06fr_0.94fr]">
            {/* Left copy */}
            <div className="hero-copy max-w-[620px]">
              <div className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/[0.07] px-3 py-1.5 backdrop-blur-md">
                <span className="h-1.5 w-1.5 rounded-full bg-champagne" />
                <span className="font-mono text-[10px] font-medium uppercase tracking-[0.18em] text-white/85">
                  Indian MSME payment prevention engine · Sec 43B(h) &amp; MSMED Act
                </span>
              </div>
              <h1 className="mt-6 max-w-[640px] text-balance font-display text-[44px] font-extrabold leading-[0.97] tracking-[-0.035em] text-white sm:text-[60px] xl:text-[72px]">
                Prevent payment delays{" "}
                <span className="bg-[linear-gradient(92deg,#FFF7E6_0%,#E5C287_55%,#F4D9A8_100%)] bg-clip-text text-transparent">
                  before Day 45.
                </span>
              </h1>
              <p className="mt-6 max-w-[520px] text-[15px] leading-relaxed text-[#D5E2DF] sm:text-[16.5px]">
                Pre-due-date 3-way matching, signed GRN locking and early dispute detection for Indian
                manufacturers supplying large corporate buyers. Zero subscriptions. Zero paid APIs.
              </p>
              <div className="mt-8 flex flex-wrap items-center gap-3.5">
                <Link
                  href="/signin?mode=signup"
                  className="inline-flex items-center gap-2 rounded-xl bg-copper px-6 py-3.5 text-[14px] font-bold text-white shadow-copper transition hover:bg-[#D06B3C] active:scale-[0.98]"
                >
                  Start free pilot
                  <ArrowRight className="h-4 w-4" strokeWidth={2} />
                </Link>
                <Link
                  href="/verify"
                  className="inline-flex items-center gap-2 rounded-xl border border-white/40 bg-white/[0.06] px-6 py-3.5 text-[14px] font-semibold text-white backdrop-blur-md transition hover:bg-white/15"
                >
                  <Play className="h-3.5 w-3.5 fill-current" strokeWidth={1.75} />
                  Watch 3-Way Match
                </Link>
              </div>
              <div className="mt-7 flex flex-wrap items-center gap-x-5 gap-y-2 text-[11.5px] font-medium text-white/70">
                <span className="inline-flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-champagne" strokeWidth={1.75} /> ₹0 stack — Ollama, RapidOCR, SQLite
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <ShieldCheck className="h-3.5 w-3.5 text-champagne" strokeWidth={1.75} /> Human approves every dispatch
                </span>
              </div>
            </div>

            {/* Right floating document constellation */}
            <div className="pg-scene-3d relative mx-auto hidden h-[500px] w-full max-w-[540px] lg:block">
              {/* Energy paths */}
              <svg className="hero-paths pointer-events-none absolute inset-0 z-[5] h-full w-full opacity-75" viewBox="0 0 540 500" fill="none" aria-hidden="true">
                <path d="M 190 74 C 236 74 238 118 252 142" stroke="#E5C287" strokeWidth="1.6" className="pg-dash" />
                <path d="M 348 168 C 318 166 314 176 308 186" stroke="#E5C287" strokeWidth="1.6" className="pg-dash" />
                <path d="M 160 368 C 186 322 204 286 222 256" stroke="#C9F2E6" strokeWidth="1.4" className="pg-dash" opacity="0.8" />
                <path d="M 270 64 C 270 88 270 96 270 120" stroke="#E5C287" strokeWidth="1.2" strokeDasharray="2 6" opacity="0.7" />
              </svg>

              {/* Countdown dial */}
              <div className="hero-dial absolute left-1/2 top-[46%] z-10 h-[168px] w-[168px] -translate-x-1/2 -translate-y-1/2 xl:left-[44%]">
                <div className="relative flex h-full w-full items-center justify-center rounded-full bg-white/95 shadow-float">
                  <svg className="absolute inset-0 h-full w-full -rotate-90" viewBox="0 0 168 168" aria-hidden="true">
                    <circle cx="84" cy="84" r="74" fill="none" stroke="rgba(12,53,60,0.1)" strokeWidth="6" />
                    <circle
                      cx="84"
                      cy="84"
                      r="74"
                      fill="none"
                      stroke="#C25E32"
                      strokeWidth="6"
                      strokeLinecap="round"
                      strokeDasharray={2 * Math.PI * 74}
                      strokeDashoffset={2 * Math.PI * 74 * (1 - 38 / 45)}
                    />
                  </svg>
                  <div className="text-center">
                    <p className="font-mono text-[9px] font-semibold uppercase tracking-[0.2em] text-ink-subtle">Day</p>
                    <p className="font-mono text-[40px] font-bold leading-none tabular-nums text-petrol">38</p>
                    <p className="font-mono text-[11px] font-semibold tabular-nums text-copper">of 45</p>
                    <p className="mt-1 text-[9px] font-semibold uppercase tracking-[0.08em] text-ink-subtle">MSMED §15</p>
                  </div>
                </div>
              </div>

              {/* 3 floating document cards */}
              <div className="hero-bob absolute left-0 top-2 z-20 w-[214px]">
                <HeroDocCard icon={FileCheck2} label="Purchase Order" refNo="PO-4500912" sub="Tata Motors Ltd · Pune Plant" amount="₹12,50,000" chip="PO Verified" chipTone="pine" />
              </div>
              <div className="hero-bob absolute right-0 top-[124px] z-20 w-[212px]">
                <HeroDocCard icon={Truck} label="Delivery GRN" refNo="DC-8842" sub="480 received · stamped" amount="480 units" chip="GRN Matched" chipTone="copper" />
              </div>
              <div className="hero-bob absolute bottom-1 left-[22px] z-20 w-[224px]">
                <HeroDocCard icon={FileText} label="Tax Invoice" refNo="INV-2026-0412" sub="18% GST · 500 units" amount="₹12,50,000" chip="TReDS Ready" chipTone="steel" />
              </div>

              {/* Status pills revealed on scroll */}
              <div className="absolute inset-x-0 bottom-[-14px] z-30 flex flex-wrap items-center justify-center gap-2">
                <StatusPill label="PO Verified" tone="pine" />
                <StatusPill label="GRN Matched" tone="white" />
                <StatusPill label="3-Way Match: Pass" tone="gold" />
                <StatusPill label="TReDS Ready" tone="white" />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ── Ecosystem strip ────────────────────────────────────────── */}
      <section className="border-b border-border bg-canvas">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-center gap-x-8 gap-y-3 px-5 py-6 sm:px-9">
          <span className="font-mono text-[10px] font-semibold uppercase tracking-[0.2em] text-ink-subtle">
            Built for your stack
          </span>
          {ECOSYSTEM.map((name) => (
            <span key={name} className="inline-flex items-center gap-2 text-[13px] font-bold tracking-tight text-[#2F4A4E]">
              <span className="h-1 w-1 rounded-full bg-copper/70" />
              {name}
            </span>
          ))}
        </div>
      </section>

      {/* ── Scene 2: Vanishing problems → materializing solution deck ── */}
      <section id="compliance" className="deck-section relative bg-canvas">
        <div className="deck-pin relative flex min-h-screen items-center overflow-hidden py-16">
          <div className="mx-auto w-full max-w-[1240px] px-5 sm:px-9">
            <div className="mb-10 flex flex-wrap items-end justify-between gap-3">
              <div>
                <p className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.2em] text-copper">
                  The old way fails · the workflow takes its place
                </p>
                <h2 className="mt-2 font-display text-[30px] font-extrabold leading-tight tracking-[-0.03em] text-petrol sm:text-[40px]">
                  Three leaks. Three deterministic fixes.
                </h2>
              </div>
              <p className="max-w-[330px] text-[13px] leading-relaxed text-ink-muted">
                Scroll to dissolve the problems and watch the PayGuard workflow lock into a balanced three-column grid.
              </p>
            </div>

            <div className="pg-scene-3d relative">
              {/* Problems stage (absolute overlay) */}
              <div className="deck-problems absolute inset-0 z-20 flex items-center justify-center">
                {PROBLEMS.map((p) => (
                  <div
                    key={p.title}
                    className="deck-problem absolute w-[min(520px,88vw)] rounded-2xl border border-brick/20 bg-white p-7 shadow-float"
                  >
                    <div className="flex items-start justify-between gap-4">
                      <div>
                        <p className="font-mono text-[34px] font-bold leading-none tabular-nums text-brick sm:text-[44px]">
                          {p.figure}
                        </p>
                        <p className="mt-3 text-[18px] font-bold tracking-tight text-petrol">{p.title}</p>
                        <p className="mt-1.5 max-w-[380px] text-[13px] leading-relaxed text-ink-muted">{p.body}</p>
                      </div>
                      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brick-soft text-brick">
                        <Landmark className="h-5 w-5" strokeWidth={1.75} />
                      </span>
                    </div>
                    <div className="mt-5 h-1.5 w-full overflow-hidden rounded-full bg-brick-soft">
                      <div className="h-full w-2/3 rounded-full bg-gradient-to-r from-brick to-copper" />
                    </div>
                  </div>
                ))}
              </div>

              {/* Solutions grid */}
              <div className="deck-solutions grid grid-cols-1 gap-4 sm:grid-cols-3 sm:gap-5">
                {SOLUTIONS.map((s) => (
                  <div key={s.title} className="deck-solution overflow-hidden rounded-2xl border border-border bg-surface shadow-card">
                    <div className={`h-1.5 w-full ${s.bar}`} />
                    <div className="p-6">
                      <span className={`inline-flex h-10 w-10 items-center justify-center rounded-xl ${s.tint}`}>
                        <s.icon className="h-5 w-5" strokeWidth={1.75} />
                      </span>
                      <p className="mt-4 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-ink-subtle">
                        {s.kicker}
                      </p>
                      <h3 className="mt-1.5 font-display text-[21px] font-bold tracking-[-0.02em] text-petrol">{s.title}</h3>
                      <p className="mt-2 text-[13px] leading-relaxed text-ink-muted">{s.body}</p>
                      <ul className="mt-4 space-y-2 border-t border-border/80 pt-4">
                        {s.points.map((pt) => (
                          <li key={pt} className="flex items-center gap-2 text-[12.5px] font-medium text-[#2F4448]">
                            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-pine" strokeWidth={1.9} />
                            {pt}
                          </li>
                        ))}
                      </ul>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ── Scene 3: Zoom portal reveal ────────────────────────────── */}
      <section id="match" className="portal-section relative bg-doc-canvas/60">
        <div className="portal-pin relative flex min-h-screen items-center justify-center overflow-hidden py-16">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(70%_60%_at_50%_40%,rgba(20,102,100,0.10),transparent_70%)]" />
          <div className="portal-frame relative z-10 w-[min(1180px,94vw)] overflow-hidden rounded-2xl border border-border bg-surface shadow-float">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3.5">
              <div className="flex items-center gap-2.5">
                <ShieldMark size={22} />
                <p className="font-mono text-[11.5px] font-semibold tabular-nums text-petrol">
                  INV-2026-08412 · Sri Balaji Engineering → Tata Motors
                </p>
              </div>
              <div className="flex items-center gap-2">
                <span className="rounded-full bg-brick-soft px-2.5 py-1 text-[10.5px] font-bold text-brick">Quantity Shortfall</span>
                <span className="rounded-full bg-pine-soft px-2.5 py-1 text-[10.5px] font-bold text-pine">Day 4 of 45</span>
                <span className="rounded-full bg-champagne-soft px-2.5 py-1 text-[10.5px] font-bold text-ochre">Audit: Active</span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2">
              {/* Left: document scan */}
              <div className="relative overflow-hidden border-b border-border bg-doc-canvas p-6 sm:border-b-0 sm:border-r sm:p-8">
                <div className="portal-invoice relative mx-auto max-w-[420px]">
                  <div className="relative overflow-hidden rounded-xl border border-border bg-white p-5 shadow-card">
                    <div className="flex items-start justify-between border-b border-dashed border-border pb-3">
                      <div>
                        <p className="font-mono text-[10px] font-bold uppercase tracking-[0.16em] text-copper">Tax Invoice</p>
                        <p className="mt-1 font-mono text-[13px] font-bold tabular-nums text-petrol">INV-2026-08412</p>
                      </div>
                      <div className="text-right text-[9.5px] leading-relaxed text-ink-subtle">
                        <p>Original for Recipient</p>
                        <p className="font-mono tabular-nums">18-12-2026</p>
                      </div>
                    </div>
                    <div className="mt-3 space-y-1.5 font-mono text-[10.5px] leading-relaxed text-[#263D41]">
                      <p className="flex justify-between gap-4"><span className="text-ink-subtle">Seller</span><span>Sri Balaji Engineering</span></p>
                      <p className="flex justify-between gap-4"><span className="text-ink-subtle">GSTIN</span><span className="tabular-nums">27AABCS1234F1Z5</span></p>
                      <p className="flex justify-between gap-4"><span className="text-ink-subtle">Buyer</span><span>Tata Motors Ltd · Pune</span></p>
                      <p className="flex justify-between gap-4"><span className="text-ink-subtle">Buyer GSTIN</span><span className="tabular-nums">27AAACT2727Q1ZW</span></p>
                      <div className="my-2 border-t border-dashed border-border" />
                      <p className="flex justify-between gap-4"><span className="text-ink-subtle">HSN</span><span className="tabular-nums">8708 · Auto components</span></p>
                      <p className="flex justify-between gap-4"><span className="text-ink-subtle">Qty</span><span className="tabular-nums">500 units @ ₹2,500</span></p>
                      <p className="flex justify-between gap-4"><span className="text-ink-subtle">Taxable</span><span className="tabular-nums">₹12,50,000.00</span></p>
                      <p className="flex justify-between gap-4"><span className="text-ink-subtle">IGST 18%</span><span className="tabular-nums">₹2,25,000.00</span></p>
                      <p className="flex justify-between gap-4 border-t border-border pt-2 text-[12px] font-bold text-petrol"><span>Total</span><span className="tabular-nums">₹14,75,000.00</span></p>
                    </div>
                    {/* Rubber stamp */}
                    <div className="absolute bottom-4 right-4 flex h-[74px] w-[74px] -rotate-12 items-center justify-center rounded-full border-2 border-copper/60 text-center font-mono text-[8.5px] font-bold uppercase leading-tight tracking-wide text-copper/80">
                      Received<br />480 units<br />DC-8842
                    </div>
                    {/* Scan sweep */}
                    <div className="portal-scan pointer-events-none absolute inset-x-0 top-0 z-30 h-[2.5px] bg-[linear-gradient(90deg,transparent,#146664_20%,#E5C287_55%,#146664_85%,transparent)] shadow-[0_0_18px_rgba(229,194,135,0.75)]" />

                    {/* Color-coded bounding boxes */}
                    <div className="portal-box absolute left-[8%] top-[24%] h-[9.5%] w-[60%] rounded-md border-2 border-pine bg-pine/[0.04]">
                      <span className="absolute -top-[11px] left-1.5 whitespace-nowrap rounded bg-pine px-1.5 py-0.5 font-mono text-[8.5px] font-bold text-white">GSTIN Matched</span>
                    </div>
                    <div className="portal-box absolute left-[8%] top-[48%] h-[9.5%] w-[52%] rounded-md border-2 border-steel bg-steel/[0.04]">
                      <span className="absolute -top-[11px] left-1.5 whitespace-nowrap rounded bg-steel px-1.5 py-0.5 font-mono text-[8.5px] font-bold text-white">HSN 8708</span>
                    </div>
                    <div className="portal-box absolute right-[5%] top-[66%] h-[17%] w-[48%] rounded-md border-2 border-copper bg-copper/[0.05]">
                      <span className="absolute -top-[11px] right-1.5 whitespace-nowrap rounded bg-copper px-1.5 py-0.5 font-mono text-[8.5px] font-bold text-white">RECEIVED 480 UNITS</span>
                    </div>
                  </div>

                  {/* Stacked delivery challan */}
                  <div className="mx-auto mt-3 w-[92%] rounded-xl border border-border bg-white/80 px-4 py-3 shadow-card backdrop-blur-sm">
                    <div className="flex items-center justify-between">
                      <span className="inline-flex items-center gap-2 font-mono text-[10px] font-semibold text-ink-muted">
                        <Truck className="h-3.5 w-3.5 text-copper" strokeWidth={1.75} /> Delivery Challan DC-8842
                      </span>
                      <span className="rounded-full bg-copper-soft px-2 py-0.5 text-[9.5px] font-bold text-copper">Stamp matched</span>
                    </div>
                  </div>
                </div>

                <div className="portal-zoomchip mx-auto mt-5 inline-flex w-full items-center justify-center gap-2 rounded-full border border-border bg-white px-3 py-1.5 font-mono text-[10px] tabular-nums text-ink-muted">
                  <Sparkles className="h-3 w-3 text-copper" strokeWidth={1.75} />
                  Zoom 100% · Confidence 99.4% · Page 1 of 2
                </div>
              </div>

              {/* Right: audit comparison */}
              <div className="bg-surface p-6 sm:p-8">
                <div className="flex items-center justify-between gap-3">
                  <h3 className="font-display text-[24px] font-extrabold tracking-[-0.025em] text-petrol">3-Way Match Audit</h3>
                  <span className="rounded-lg border border-border bg-canvas px-2.5 py-1 font-mono text-[10px] font-semibold tabular-nums text-ink-muted">
                    29 checks
                  </span>
                </div>

                <div className="mt-4 space-y-2.5">
                  {[
                    { name: "Purchase Order", ref: "PO-4500912 · 500 units · ₹12,50,000", status: "Matched", border: "border-l-pine", badge: "bg-pine-soft text-pine" },
                    { name: "Delivery Challan GRN", ref: "DC-8842 · 480 units · ₹12,00,000", status: "Variance", border: "border-l-copper", badge: "bg-copper-soft text-copper" },
                    { name: "Tax Invoice", ref: "INV-2026-08412 · 500 units · ₹12,50,000", status: "Matches PO", border: "border-l-steel", badge: "bg-steel-soft text-steel" },
                  ].map((row) => (
                    <div key={row.name} className={`flex items-center justify-between gap-3 rounded-lg border border-border border-l-4 bg-white px-3.5 py-3 shadow-[0_1px_2px_rgba(12,53,60,0.03)] ${row.border}`}>
                      <div className="min-w-0">
                        <p className="text-[12.5px] font-bold text-petrol">{row.name}</p>
                        <p className="mt-0.5 truncate font-mono text-[10.5px] tabular-nums text-ink-subtle">{row.ref}</p>
                      </div>
                      <span className={`shrink-0 rounded-full px-2.5 py-1 text-[10px] font-bold ${row.badge}`}>{row.status}</span>
                    </div>
                  ))}
                </div>

                {/* Shortfall bar */}
                <div className="mt-5">
                  <div className="mb-1.5 flex items-center justify-between font-mono text-[10.5px] font-semibold tabular-nums">
                    <span className="text-petrol">480 received</span>
                    <span className="text-copper">-20 shortfall · 500 billed</span>
                  </div>
                  <div className="flex h-3.5 w-full overflow-hidden rounded-full bg-canvas">
                    <div className="portal-shortfall-fill h-full w-[96%] rounded-l-full bg-[linear-gradient(90deg,#0C353C,#146664)]" />
                    <div className="h-full flex-1 bg-[repeating-linear-gradient(135deg,#C25E32,#C25E32_4px,#B83B48_4px,#B83B48_8px)]" />
                  </div>
                </div>

                {/* Callout */}
                <div className="portal-callout mt-4 rounded-xl border border-brick/25 bg-brick-soft p-3.5">
                  <p className="text-[13px] font-bold text-brick">Shortfall: 20 units (-₹50,000)</p>
                  <p className="mt-1 text-[11.5px] leading-relaxed text-[#7A343B]">
                    GRN DC-8842 records 480 units against PO-4500912 for 500. Do not submit the invoice — raise a
                    quantity clarification first.
                  </p>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-2">
                  {["Supplier GSTIN", "HSN Code 8708", "Udyam Registration", "18% GST Math"].map((c) => (
                    <div key={c} className="flex items-center gap-2 rounded-lg bg-canvas/70 px-2.5 py-2 text-[11.5px] font-semibold text-[#2F4448]">
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-pine" strokeWidth={1.9} />
                      {c}
                    </div>
                  ))}
                </div>

                <div className="mt-5 flex flex-wrap items-center gap-2.5">
                  <Link
                    href="/verify"
                    className="inline-flex items-center gap-2 rounded-lg bg-copper px-4 py-2.5 text-[12.5px] font-bold text-white shadow-sm transition hover:bg-[#AB4E28]"
                  >
                    Hold &amp; alert supplier
                  </Link>
                  <Link
                    href="/verify"
                    className="inline-flex items-center gap-2 rounded-lg border border-border bg-white px-4 py-2.5 text-[12.5px] font-semibold text-petrol transition hover:border-pine/40 hover:bg-canvas"
                  >
                    View audit trail
                    <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                  </Link>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ── Scene 4: Horizontal floating automation pipeline ───────── */}
      <section id="automation" className="pipeline-section relative bg-canvas">
        <div className="pipeline-pin relative flex h-screen flex-col justify-center overflow-hidden">
          <div className="mx-auto flex w-full max-w-[1240px] items-end justify-between gap-4 px-5 pb-7 sm:px-9">
            <div>
              <p className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.2em] text-copper">
                Horizontal automation pipeline · 100% free stack
              </p>
              <h2 className="mt-2 font-display text-[30px] font-extrabold leading-tight tracking-[-0.03em] text-petrol sm:text-[40px]">
                Five zero-cost loops. One native scroll.
              </h2>
            </div>
            <p className="hidden items-center gap-2 font-mono text-[10.5px] font-semibold uppercase tracking-[0.16em] text-ink-subtle md:flex">
              Scroll to glide <ArrowRight className="h-3.5 w-3.5 text-copper" strokeWidth={1.75} />
            </p>
          </div>

          <div className="pipeline-viewport relative w-full overflow-hidden pb-12 pt-6">
            <div className="pipeline-track relative flex w-max items-center gap-6 px-[6vw]">
              {/* Connecting energy path */}
              <svg className="pointer-events-none absolute inset-x-0 top-1/2 h-[230px] w-full -translate-y-1/2" viewBox="0 0 2400 230" preserveAspectRatio="none" fill="none" aria-hidden="true">
                <path
                  d="M 0 118 C 220 40 420 190 640 112 S 1060 36 1280 112 S 1700 190 1920 112 S 2260 44 2400 116"
                  stroke="rgba(20,102,100,0.18)"
                  strokeWidth="1.6"
                />
                <path
                  className="pipeline-line-draw"
                  d="M 0 118 C 220 40 420 190 640 112 S 1060 36 1280 112 S 1700 190 1920 112 S 2260 44 2400 116"
                  stroke="#C25E32"
                  strokeWidth="2"
                  strokeDasharray="12 14"
                />
              </svg>

              {LOOPS.map((loop, i) => (
                <article
                  key={loop.n}
                  className={`pipeline-card relative w-[300px] shrink-0 overflow-hidden rounded-2xl border border-border bg-surface p-6 shadow-card sm:w-[390px] ${
                    i % 2 === 0 ? "-translate-y-[18px]" : "translate-y-[18px]"
                  }`}
                >
                  <div className={`absolute inset-x-0 top-0 h-1 ${loop.accent}`} />
                  <div className="flex items-center justify-between">
                    <span className={`inline-flex h-10 w-10 items-center justify-center rounded-xl ${loop.tag}`}>
                      <loop.icon className="h-5 w-5" strokeWidth={1.75} />
                    </span>
                    <span className="font-mono text-[26px] font-bold leading-none tabular-nums text-border">{loop.n}</span>
                  </div>
                  <h3 className="mt-4 font-display text-[20px] font-bold leading-snug tracking-[-0.02em] text-petrol">
                    {loop.title}
                  </h3>
                  <p className="mt-2 text-[13px] leading-relaxed text-ink-muted">{loop.body}</p>
                  <div className="mt-4 flex items-center gap-2 border-t border-border/80 pt-3.5 font-mono text-[10px] font-semibold uppercase tracking-[0.1em] text-ink-subtle">
                    <span className="h-1 w-1 rounded-full bg-copper" />
                    {loop.meta}
                  </div>
                </article>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* ── Scene 5: Magnetic horizon CTA footer ───────────────────── */}
      <section id="pricing" className="relative bg-canvas px-5 pb-10 pt-16 sm:px-9">
        <div className="grain relative mx-auto max-w-[1240px] overflow-hidden rounded-[28px] bg-[linear-gradient(120deg,#0C353C_0%,#0E4D4A_42%,#146664_72%,#D8B579_100%)] px-6 py-16 text-center shadow-float sm:px-12 sm:py-20">
          <div className="pg-breathe pointer-events-none absolute -right-16 -top-20 h-[300px] w-[300px] rounded-full bg-champagne/35 blur-[90px]" />
          <div className="pointer-events-none absolute -bottom-24 -left-10 h-[260px] w-[260px] rounded-full bg-pine/50 blur-[90px]" />
          <div className="relative z-10 mx-auto max-w-[760px]">
            <p className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.22em] text-champagne">
              ₹0 subscription · local-first · no credit card
            </p>
            <h2 className="mt-4 font-display text-[34px] font-extrabold leading-[1.05] tracking-[-0.035em] text-white sm:text-[52px]">
              Stop payment delays before they start.
            </h2>
            <p className="mx-auto mt-4 max-w-[560px] text-[14.5px] leading-relaxed text-[#D9E5E1]">
              Run the entire prevention workflow on your own laptop: Ollama or Gemini free tier, on-device OCR,
              free SMTP / IMAP, Telegram approvals and wa.me links.
            </p>
            <div className="mt-8 flex flex-col items-center justify-center gap-4 sm:flex-row">
              <MagneticCta />
              <div className="flex items-center gap-2">
                <Link
                  href="/verify"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/30 bg-white/[0.06] px-4 py-2.5 text-[12.5px] font-semibold text-white backdrop-blur transition hover:bg-white/15"
                >
                  Watch 3-Way Match
                </Link>
                <Link
                  href="/approvals"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/30 bg-white/[0.06] px-4 py-2.5 text-[12.5px] font-semibold text-white backdrop-blur transition hover:bg-white/15"
                >
                  Approval workbench
                </Link>
              </div>
            </div>
          </div>
        </div>

        <footer className="mx-auto mt-8 flex max-w-[1240px] flex-col items-center justify-between gap-3 border-t border-border pt-6 text-[11.5px] text-ink-subtle sm:flex-row">
          <div className="flex items-center gap-2">
            <Logo />
            <span className="ml-2">Pre-due-date invoice verification for Indian MSME manufacturers.</span>
          </div>
          <span className="font-mono text-[10.5px] tabular-nums">MSMED §15/§16 · Income-tax §43B(h) · 100% free stack</span>
        </footer>
      </section>
    </div>
  );
}
