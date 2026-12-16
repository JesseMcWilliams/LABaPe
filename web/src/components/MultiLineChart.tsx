// One chart, several lines over time (the dashboard's temperatures: a line per KVM host). Plain SVG, no library.
// Hovering shows the nearest time and every line's value then. Colours are the Okabe-Ito set, which stays apart for
// the common kinds of colour blindness; each line is also named in the legend and in the readout.
import { useState } from "react";
import { Box, Stack, Typography } from "@mui/material";

export interface Line { name: string; points: { t: number; v: number | null }[] }

const COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#F0E442", "#000000"];
const L = 44, R = 12, T = 12, B = 26;
const full = (t: number) => new Date(t).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const stamp = (t: number, span: number) => span > 36 * 3600e3
  ? new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" })
  : new Date(t).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });

export default function MultiLineChart({ title, lines, from, to, unit = "", threshold, W = 760, H = 220 }: {
  title: string; lines: Line[]; from: number; to: number; unit?: string; threshold?: number; W?: number; H?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const all = lines.flatMap((l) => l.points.filter((p) => p.v !== null) as { t: number; v: number }[]);
  if (all.length === 0) return <Typography variant="body2" color="text.secondary">No readings in this range yet.</Typography>;
  const lo = Math.floor(Math.min(...all.map((p) => p.v)) / 5) * 5 - 5, hi = Math.ceil(Math.max(threshold ?? 0, ...all.map((p) => p.v)) / 5) * 5 + 5;
  const x = (t: number) => L + ((t - from) / Math.max(1, to - from)) * (W - L - R);
  const y = (v: number) => T + (1 - (v - lo) / Math.max(1, hi - lo)) * (H - T - B);
  const ticks = Array.from({ length: 5 }, (_, i) => lo + ((hi - lo) * i) / 4);
  const times = [...new Set(all.map((p) => p.t))].sort((a, b) => a - b);
  const near = (e: React.MouseEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * W;
    setHover(times.reduce((b, t) => (Math.abs(x(t) - px) < Math.abs(x(b) - px) ? t : b), times[0]));
  };
  const at = (l: Line, t: number) => l.points.find((p) => p.t === t && p.v !== null)?.v ?? null;
  const readout = hover !== null ? lines.map((l, i) => ({ l, i, v: at(l, hover) })).filter((r) => r.v !== null) : [];
  return (
    <Box>
      <Typography variant="subtitle2" sx={{ mb: 0.5 }}>{title}</Typography>
      <Stack direction="row" spacing={2} useFlexGap sx={{ flexWrap: "wrap", mb: 0.5 }}>
        {lines.map((l, i) => {
          const last = [...l.points].reverse().find((p) => p.v !== null);
          return (
            <Typography key={l.name} variant="caption" sx={{ display: "flex", alignItems: "center", gap: 0.5 }}>
              <span style={{ width: 14, height: 3, background: COLORS[i % COLORS.length], display: "inline-block" }} />
              {l.name}{last ? ` ${Math.round((last.v as number) * 10) / 10}${unit}` : ""}
            </Typography>
          );
        })}
      </Stack>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ maxWidth: W, display: "block" }} onMouseMove={near} onMouseLeave={() => setHover(null)}
        role="img" aria-label={`${title}: ${lines.map((l) => l.name).join(", ")}`}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="currentColor" opacity={0.12} />
            <text x={L - 6} y={y(v) + 4} textAnchor="end" fontSize={11} fill="currentColor" opacity={0.7}>{Math.round(v)}{unit}</text>
          </g>
        ))}
        {[from, (from + to) / 2, to].map((t, i) => (
          <text key={i} x={x(t)} y={H - 8} textAnchor={i === 0 ? "start" : i === 2 ? "end" : "middle"} fontSize={11} fill="currentColor" opacity={0.7}>{stamp(t, to - from)}</text>
        ))}
        {threshold !== undefined && <line x1={L} x2={W - R} y1={y(threshold)} y2={y(threshold)} stroke="#d32f2f" strokeDasharray="4 3" opacity={0.7} />}
        {lines.map((l, i) => {
          const pts = l.points.filter((p) => p.v !== null) as { t: number; v: number }[];
          return <path key={l.name} d={pts.map((p, k) => `${k ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ")}
            fill="none" stroke={COLORS[i % COLORS.length]} strokeWidth={1.8} strokeLinejoin="round" />;
        })}
        {hover !== null && (
          <g pointerEvents="none">
            <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} stroke="currentColor" opacity={0.4} />
            {readout.map((r) => <circle key={r.l.name} cx={x(hover)} cy={y(r.v as number)} r={3.5} fill={COLORS[r.i % COLORS.length]} />)}
          </g>
        )}
      </svg>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ minHeight: 20 }}>
        {hover !== null && `${full(hover)}: ${readout.map((r) => `${r.l.name} ${Math.round((r.v as number) * 10) / 10}${unit}`).join(" · ")}`}
      </Typography>
    </Box>
  );
}
