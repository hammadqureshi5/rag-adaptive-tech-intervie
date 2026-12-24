import { Check, CircleDashed, CircleSlash, Clock, FileCheck, Loader2, Minus, PenLine, TrendingDown, TrendingUp, TriangleAlert, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import type { InterviewStatus, Verdict } from "@/api/recruiter";
import { cn } from "@/lib/utils";

const TONES = {
  neutral: "bg-muted text-foreground",
  good: "bg-accent text-success",
  accent: "bg-accent text-accent-foreground",
  warning: "bg-warning text-warning-foreground",
};

export function Badge({ icon: Icon, tone = "neutral", children, className }: { icon?: LucideIcon; tone?: keyof typeof TONES; children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex w-fit items-center gap-1.5 rounded-md px-2 py-0.5 text-sm font-medium whitespace-nowrap", TONES[tone], className)}>
      {Icon && <Icon className="size-3.5 shrink-0" aria-hidden />}
      {children}
    </span>
  );
}

const VERDICTS: Record<Verdict, [string, LucideIcon, keyof typeof TONES]> = {
  confirmed: ["Confirmed", Check, "good"],
  understated: ["Understated", TrendingUp, "accent"],
  overstated: ["Overstated", TrendingDown, "warning"],
  not_claimed: ["Not claimed", Minus, "neutral"],
  insufficient_evidence: ["Not enough evidence", CircleDashed, "neutral"],
};
export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  const [label, icon, tone] = VERDICTS[verdict];
  return <Badge icon={icon} tone={tone}>{label}</Badge>;
}

export const STATUS_LABELS: Record<InterviewStatus, string> = {
  processing: "Preparing",
  review: "Checking CV",
  ready: "Not started",
  interviewing: "In progress",
  reporting: "Finishing",
  completed: "Completed",
  failed: "Failed",
};
const STATUS_STYLE: Record<InterviewStatus, [LucideIcon, keyof typeof TONES]> = {
  processing: [Loader2, "neutral"],
  review: [FileCheck, "neutral"],
  ready: [Clock, "neutral"],
  interviewing: [PenLine, "accent"],
  reporting: [Loader2, "accent"],
  completed: [Check, "good"],
  failed: [TriangleAlert, "warning"],
};
export function StatusBadge({ status }: { status: InterviewStatus }) {
  const [icon, tone] = STATUS_STYLE[status];
  return <Badge icon={icon} tone={tone}>{STATUS_LABELS[status]}</Badge>;
}

export function SourceBadge({ source, mode }: { source: "bank" | "generated" | "bank_fallback"; mode?: string }) {
  if (source === "generated") return <Badge tone="accent">{mode === "generate_no_retrieval" ? "Generated (no RAG)" : "Generated (RAG)"}</Badge>;
  return source === "bank" ? <Badge>Bank</Badge> : <Badge icon={CircleSlash}>Bank (fallback)</Badge>;
}
