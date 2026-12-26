"use client";

import type { CSSProperties, MouseEvent, ReactNode } from "react";

/**
 * Reusable cursor-tracked spotlight card.
 * Tracks --mouse-x / --mouse-y to paint a refined champagne-gold & sea-pine
 * border sheen (capped at low opacity — tasteful, never loud).
 */
export function SpotlightCard({
  children,
  className = "",
  glow = "rgba(229, 194, 135, 0.20)",
  borderGlow = "rgba(229, 194, 135, 0.55)",
  style,
  id,
}: {
  children: ReactNode;
  className?: string;
  glow?: string;
  borderGlow?: string;
  style?: CSSProperties;
  id?: string;
}) {
  function handleMove(e: MouseEvent<HTMLDivElement>) {
    const el = e.currentTarget;
    const rect = el.getBoundingClientRect();
    el.style.setProperty("--mouse-x", `${e.clientX - rect.left}px`);
    el.style.setProperty("--mouse-y", `${e.clientY - rect.top}px`);
  }

  return (
    <div
      id={id}
      onMouseMove={handleMove}
      className={`spotlight-card ${className}`}
      style={
        {
          "--spot-color": glow,
          "--spot-border": borderGlow,
          ...style,
        } as CSSProperties
      }
    >
      {children}
    </div>
  );
}
