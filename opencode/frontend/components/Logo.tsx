import Link from "next/link";

export function ShieldMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={Math.round(size * 1.08)} viewBox="0 0 26 28" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="pg-shield-copper" x1="4" y1="1" x2="22" y2="27" gradientUnits="userSpaceOnUse">
          <stop stopColor="#E08A57" />
          <stop offset="0.52" stopColor="#C25E32" />
          <stop offset="1" stopColor="#9D4620" />
        </linearGradient>
      </defs>
      <path
        d="M13 1.4 24.2 5.3v8.3c0 6.1-4.7 10.6-11.2 13.1C6.5 24.2 1.8 19.7 1.8 13.6V5.3L13 1.4Z"
        fill="url(#pg-shield-copper)"
      />
      <path
        d="M13 1.4 24.2 5.3v8.3c0 6.1-4.7 10.6-11.2 13.1V1.4Z"
        fill="#0C353C"
        fillOpacity="0.16"
      />
      <path d="m8.1 13.9 3.4 3.5 6.5-7.2" stroke="#FFF8EE" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Logo({
  light = false,
  compact = false,
  href = "/",
}: {
  light?: boolean;
  compact?: boolean;
  href?: string;
}) {
  return (
    <Link href={href} className="group inline-flex items-center gap-2.5" aria-label="PayGuard home">
      <ShieldMark />
      {!compact && (
        <span
          className={`font-display text-[19px] font-extrabold tracking-[-0.03em] ${
            light ? "text-white" : "text-petrol"
          }`}
        >
          Pay<span className={light ? "text-champagne" : "text-copper"}>Guard</span>
        </span>
      )}
    </Link>
  );
}
