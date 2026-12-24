import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Card } from "@/components/ui/primitives";

interface StatusMessageProps {
  icon: LucideIcon;
  title: string;
  children: ReactNode;
  action?: ReactNode;
}

/** Full-page message for errors, empty states and closed links. */
export function StatusMessage({ icon: Icon, title, children, action }: StatusMessageProps) {
  return (
    <Card>
      <Icon className="size-8 text-primary" aria-hidden />
      <h1 className="mt-4 text-2xl font-semibold">{title}</h1>
      <div className="mt-2 max-w-prose text-muted-foreground">{children}</div>
      {action && <div className="mt-6">{action}</div>}
    </Card>
  );
}
