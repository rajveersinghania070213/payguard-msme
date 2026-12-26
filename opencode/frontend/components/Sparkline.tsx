"use client";

import { motion } from "motion/react";

function buildPaths(values: number[], width: number, height: number, pad = 4): { line: string; area: string } {
  const pts = values.map((v, i) => {
    const x = values.length <= 1 ? width / 2 : (i / (values.length - 1)) * width;
    return { x, y: 0, v };
  });
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  for (const p of pts) {
    p.y = pad + (1 - (p.v - min) / span) * (height - pad * 2);
  }
  // Catmull-Rom → cubic Bezier for a smooth curved sparkline
  let line = `M ${pts[0].x.toFixed(2)} ${pts[0].y.toFixed(2)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[Math.max(0, i - 1)];
    const p1 = pts[i];
    const p2 = pts[i + 1];
    const p3 = pts[Math.min(pts.length - 1, i + 2)];
    const c1x = p1.x + (p2.x - p0.x) / 6;
    const c1y = p1.y + (p2.y - p0.y) / 6;
    const c2x = p2.x - (p3.x - p1.x) / 6;
    const c2y = p2.y - (p3.y - p1.y) / 6;
    line += ` C ${c1x.toFixed(2)} ${c1y.toFixed(2)}, ${c2x.toFixed(2)} ${c2y.toFixed(2)}, ${p2.x.toFixed(2)} ${p2.y.toFixed(2)}`;
  }
  const area = `${line} L ${width} ${height} L 0 ${height} Z`;
  return { line, area };
}

export function Sparkline({
  values,
  stroke = "#E5C287",
  fillFrom = "rgba(229, 194, 135, 0.35)",
  height = 44,
  width = 200,
  id,
  delay = 0,
}: {
  values: number[];
  stroke?: string;
  fillFrom?: string;
  height?: number;
  width?: number;
  id: string;
  delay?: number;
}) {
  const { line, area } = buildPaths(values, width, height);
  const gradId = `spark-${id}`;
  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      className="block w-full overflow-visible"
      style={{ height }}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={fillFrom} />
          <stop offset="100%" stopColor="rgba(255,255,255,0)" />
        </linearGradient>
      </defs>
      <motion.path
        d={area}
        fill={`url(#${gradId})`}
        initial={{ opacity: 0 }}
        whileInView={{ opacity: 1 }}
        viewport={{ once: true }}
        transition={{ duration: 0.9, delay: delay + 0.35, ease: "easeOut" }}
      />
      <motion.path
        d={line}
        fill="none"
        stroke={stroke}
        strokeWidth={2.25}
        strokeLinecap="round"
        strokeLinejoin="round"
        initial={{ pathLength: 0, opacity: 0.4 }}
        whileInView={{ pathLength: 1, opacity: 1 }}
        viewport={{ once: true }}
        transition={{ duration: 1.3, delay, ease: "easeInOut" }}
      />
    </svg>
  );
}
