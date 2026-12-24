import type { ReactNode } from "react";
import {
  CartesianGrid, Line, LineChart, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart, ReferenceLine,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import type { SkillReport } from "@/api/recruiter";
import { VerdictBadge } from "@/components/badges";
import { capitalise, levelNumber, LEVELS, percent, type CompareRow, type PathPoint } from "@/lib/report";
import { cn } from "@/lib/utils";

const INK = "var(--muted-foreground)";
const SERIES = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)"];
const REQUIRED = { name: "Level the job needs", color: "var(--chart-neutral)" };

function Key({ items }: { items: { name: string; color: string; line?: boolean }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
      {items.map(({ name, color, line }) => (
        <li key={name} className="flex items-center gap-2">
          <span aria-hidden className={cn("w-3.5 rounded-sm", line ? "h-0.5" : "h-3")} style={{ background: color }} />
          {name}
        </li>
      ))}
    </ul>
  );
}

function Tip({ title, rows }: { title: string; rows: { label: string; value: ReactNode; color?: string }[] }) {
  return (
    <div className="rounded-md border bg-card px-3 py-2 text-sm shadow-md">
      <p className="font-medium">{title}</p>
      {rows.map(({ label, value, color }) => (
        <p key={label} className="flex items-center gap-2">
          {color && <span aria-hidden className="h-0.5 w-3" style={{ background: color }} />}
          <span className="text-muted-foreground">{label}</span>
          <span className="ml-auto pl-3 font-medium tabular-nums">{value}</span>
        </p>
      ))}
    </div>
  );
}

/** Semicircle gauge. One colour: there is no validated pass mark to colour by. */
export function FitGauge({ value }: { value: number | null }) {
  const length = Math.PI * 80;
  return (
    <div className="relative w-52 shrink-0" role="img" aria-label={value === null ? "No job fit score" : `Job fit ${Math.round(value)} out of 100`}>
      <svg viewBox="0 0 200 112" aria-hidden>
        <path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="var(--accent)" strokeWidth="16" strokeLinecap="round" />
        {value !== null && value > 0 && (
          <path d="M20 100 A80 80 0 0 1 180 100" fill="none" stroke="var(--chart-1)" strokeWidth="16" strokeLinecap="round"
                strokeDasharray={`${(value / 100) * length} ${length}`} />
        )}
      </svg>
      <p aria-hidden className="absolute inset-x-0 bottom-0 text-center">
        <span className="text-5xl font-semibold">{value === null ? "–" : Math.round(value)}</span>
        <span className="text-muted-foreground"> / 100</span>
      </p>
    </div>
  );
}

/** Slim bar with its value printed beside it, for tables. */
export function FitBar({ value }: { value: number | null }) {
  if (value === null) return <span className="text-muted-foreground">–</span>;
  return (
    <span className="flex items-center gap-3">
      <span className="w-7 text-right font-medium tabular-nums">{Math.round(value)}</span>
      <span aria-hidden className="h-2 w-28 overflow-hidden rounded-full bg-accent">
        <span className="block h-full rounded-r bg-chart-1" style={{ width: `${value}%` }} />
      </span>
    </span>
  );
}

interface SkillRadarProps {
  rows: CompareRow[];
  names: string[];
  required: number;
  summary: string;
}

/** Up to three candidates against the job's level. Axes are skills; 0 is the centre, 100 the edge. */
export function SkillRadar({ rows, names, required, summary }: SkillRadarProps) {
  if (rows.length < 3)
    return <p className="text-muted-foreground">A radar chart needs at least three assessed skills. The table below has every value.</p>;
  const data = rows.map((r) => ({ skill: r.display, required: required * 100, ...Object.fromEntries(r.values.map((v, i) => [`c${i}`, v === null ? null : v * 100])) }));
  return (
    <figure aria-label={summary}>
      <Key items={[...names.map((name, i) => ({ name, color: SERIES[i]! })), { ...REQUIRED, line: true }]} />
      <div className="mt-2 h-96 [&_.recharts-surface]:overflow-visible">
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 480, height: 384 }}>
          <RadarChart data={data} outerRadius="64%" accessibilityLayer={false}>
            <PolarGrid stroke="var(--chart-grid)" />
            <PolarAngleAxis dataKey="skill" tick={{ fill: INK, fontSize: 13 }} />
            <PolarRadiusAxis domain={[0, 100]} ticks={[50, 100] as never} angle={90 - 180 / rows.length /* between two skills, clear of their labels */} axisLine={false} tick={{ fill: INK, fontSize: 11 }} />
            <Radar dataKey="required" stroke={REQUIRED.color} strokeWidth={2} fill="none" isAnimationActive={false} />
            {names.map((name, i) => (
              <Radar key={name} dataKey={`c${i}`} stroke={SERIES[i]} strokeWidth={2} fill={SERIES[i]} fillOpacity={0.1} isAnimationActive={false}
                     dot={{ r: 4, fill: SERIES[i], fillOpacity: 1, stroke: "var(--card)", strokeWidth: 2 }} />
            ))}
            <Tooltip
              content={({ active, payload }) => {
                const row = payload?.[0]?.payload as Record<string, number | string | null> | undefined;
                if (!active || !row) return null;
                return (
                  <Tip title={String(row.skill)} rows={[
                    ...names.map((name, i) => ({ label: name, color: SERIES[i], value: row[`c${i}`] == null ? "Not assessed" : Math.round(Number(row[`c${i}`])) })),
                    { label: REQUIRED.name, color: REQUIRED.color, value: Math.round(Number(row.required)) },
                  ]} />
                );
              }}
            />
          </RadarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

function LevelBar({ level, color, label }: { level: number | null; color: string; label: string }) {
  return (
    <div className="flex h-4 items-center">
      <span className="sr-only">{label}: </span>
      {level ? (
        <span aria-hidden className="h-3 rounded-r" style={{ width: `${(level / 3) * 100}%`, background: color }} />
      ) : null}
      <span className={cn("text-xs text-muted-foreground", level ? "sr-only" : "pl-2")}>{level ? LEVELS[level - 1] : "not known"}</span>
    </div>
  );
}

/** Paired bars per skill on the three-step level scale, with the verdict beside them. */
export function ClaimedVsShown({ skills }: { skills: SkillReport[] }) {
  return (
    <figure aria-label="Level claimed in the CV and level shown in the interview, for each skill">
      <Key items={[{ name: "Claimed in CV", color: "var(--chart-neutral)" }, { name: "Shown in interview", color: "var(--chart-1)" }]} />
      <ul className="mt-4 space-y-4">
        {skills.map((s) => (
          <li key={s.key}>
            <div className="mb-1 flex flex-wrap items-center justify-between gap-x-4">
              <span className="font-medium">{s.display}</span>
              <VerdictBadge verdict={s.verdict} />
            </div>
            <div className="border-l border-chart-neutral bg-[linear-gradient(to_right,transparent_calc(100%-1px),var(--chart-grid)_0)] bg-[length:33.333%_100%]">
              <LevelBar level={levelNumber(s.claimed_level)} color="var(--chart-neutral)" label="Claimed" />
              <LevelBar level={levelNumber(s.demonstrated_level)} color="var(--chart-1)" label="Shown" />
            </div>
          </li>
        ))}
      </ul>
      <div aria-hidden className="mt-2 grid grid-cols-3 text-right text-xs text-muted-foreground">
        {LEVELS.map((l) => <span key={l}>{capitalise(l)}</span>)}
      </div>
    </figure>
  );
}

function PathTick({ x, y, payload, points }: { x?: number | string; y?: number | string; payload?: { value: number }; points: PathPoint[] }) {
  const point = points[payload?.value ?? 0];
  if (!point) return null;
  return (
    <text x={x} y={Number(y) + 12} textAnchor="middle" fontSize={12} fill={INK}>
      <tspan>{point.question === null ? "Start" : `Q${point.question}`}</tspan>
      <tspan x={x} dy={15}>Tier {point.tier}</tspan>
    </text>
  );
}

/** P after each answer. Tier is labelled under each point rather than given a second axis. */
export function PathChart({ name, points, high, low }: { name: string; points: PathPoint[]; high: number; low: number }) {
  const summary = `${name}: ${points.map((p) => `${p.question === null ? "start" : `question ${p.question}`} ${percent(p.p)}, tier ${p.tier}`).join("; ")}`;
  return (
    <figure aria-label={summary}>
      <figcaption className="font-medium">{name}</figcaption>
      <div className="h-48">
        <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 320, height: 192 }}>
          <LineChart data={points} margin={{ top: 12, right: 24, left: -20, bottom: 18 }} accessibilityLayer={false}>
            <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
            <XAxis dataKey="step" type="number" domain={[0, points.length - 1]} ticks={points.map((p) => p.step)} interval={0} padding={{ left: 18, right: 8 }}
                   tickLine={false} axisLine={{ stroke: "var(--chart-neutral)" }} tick={(props) => <PathTick {...props} points={points} />} />
            <YAxis domain={[0, 1]} ticks={[0, 0.5, 1]} tickFormatter={(v: number) => percent(v)} tickLine={false} axisLine={false} tick={{ fill: INK, fontSize: 12 }} />
            <ReferenceLine y={high} stroke="var(--chart-neutral)" strokeWidth={1} label={{ value: "Tier up", position: "insideTopLeft", fill: INK, fontSize: 11 }} />
            <ReferenceLine y={low} stroke="var(--chart-neutral)" strokeWidth={1} label={{ value: "Tier down", position: "insideBottomLeft", fill: INK, fontSize: 11 }} />
            <Line dataKey="p" type="linear" stroke="var(--chart-1)" strokeWidth={2} isAnimationActive={false}
                  dot={{ r: 4, fill: "var(--chart-1)", stroke: "var(--card)", strokeWidth: 2 }} activeDot={{ r: 6 }} />
            <Tooltip
              cursor={{ stroke: "var(--chart-neutral)" }}
              content={({ active, payload }) => {
                const p = payload?.[0]?.payload as PathPoint | undefined;
                if (!active || !p) return null;
                return (
                  <Tip title={p.question === null ? "Starting estimate" : `After question ${p.question}`}
                       rows={[...(p.score === null ? [] : [{ label: "Answer score", value: percent(p.score) }]), { label: "Estimate (P)", value: percent(p.p) }, { label: "Tier", value: p.tier }]} />
                );
              }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}
