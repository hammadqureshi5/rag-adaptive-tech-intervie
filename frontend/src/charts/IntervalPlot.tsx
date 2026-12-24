import type { RunDetail } from "@/api/admin";

type Plot = NonNullable<RunDetail["summary"]>["plots"][number];

/** Round limits that contain every value: 0 to 1 for metrics on that scale, otherwise whole steps. */
export function axisRange(rows: Plot["rows"]): [number, number] {
  const values = rows.flatMap((r) => [r.value, r.low, r.high]).filter((v): v is number => v !== null);
  const low = Math.min(0, ...values);
  const high = Math.max(...values, 0);
  if (high <= 0.25) return [low < 0 ? -1 : 0, 0.25];
  if (high <= 1) return [low < 0 ? -1 : 0, 1];
  return [Math.floor(low), Math.ceil(high)];
}

const show = (v: number | null) => (v === null ? "–" : v.toFixed(2));

/** Dot with its 95% interval per row, value printed beside it. One colour: rows are named, not colour-coded. */
export function IntervalPlot({ plot }: { plot: Plot }) {
  const [min, max] = axisRange(plot.rows);
  const at = (v: number) => `${((v - min) / (max - min)) * 100}%`;
  return (
    <figure aria-label={`${plot.title}. ${plot.rows.map((r) => `${r.label}: ${show(r.value)}, from ${show(r.low)} to ${show(r.high)}`).join("; ")}`}>
      <figcaption className="font-medium">{plot.title}</figcaption>
      <ul className="mt-3 space-y-3 sm:space-y-1" aria-hidden>
        {plot.rows.map((r) => (
          <li key={r.label} title={`${show(r.low)} to ${show(r.high)}`} className="grid grid-cols-[1fr_2.75rem] items-center gap-x-3 sm:grid-cols-[15rem_1fr_2.75rem]">
            <span className="col-span-2 text-sm sm:col-span-1">{r.label}</span>
            <span className="relative h-7 border-l border-chart-neutral bg-[linear-gradient(to_right,transparent_calc(100%-1px),var(--chart-grid)_0)] bg-[length:25%_100%]">
              {r.low !== null && r.high !== null && <span className="absolute top-1/2 h-0.5 -translate-y-1/2 bg-chart-1" style={{ left: at(r.low), width: `calc(${at(r.high)} - ${at(r.low)})` }} />}
              {r.value !== null && <span className="absolute top-1/2 size-3 -translate-1/2 rounded-full border-2 border-card bg-chart-1" style={{ left: at(r.value) }} />}
            </span>
            <span className="text-right font-medium tabular-nums">{show(r.value)}</span>
          </li>
        ))}
      </ul>
      <div aria-hidden className="mt-1 grid grid-cols-[1fr_2.75rem] gap-x-3 text-xs text-muted-foreground sm:grid-cols-[15rem_1fr_2.75rem]">
        <span className="hidden sm:block" />
        <span className="flex justify-between tabular-nums"><span>{min}</span><span>{(min + max) / 2}</span><span>{max}</span></span>
      </div>
    </figure>
  );
}
