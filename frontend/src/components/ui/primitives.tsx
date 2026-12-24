import { Check } from "lucide-react";
import { Checkbox as CheckboxPrimitive, Progress as ProgressPrimitive } from "radix-ui";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export const Card = ({ className, ...props }: ComponentProps<"section">) => (
  <section className={cn("rounded-xl border bg-card p-6 sm:p-8", className)} {...props} />
);

export const Skeleton = ({ className, ...props }: ComponentProps<"div">) => (
  <div aria-hidden className={cn("animate-pulse rounded-md bg-muted", className)} {...props} />
);

export const Textarea = ({ className, ...props }: ComponentProps<"textarea">) => (
  <textarea
    className={cn("w-full rounded-md border border-input bg-card px-4 py-3 text-base placeholder:text-muted-foreground disabled:opacity-60", className)}
    {...props}
  />
);

export const Input = ({ className, ...props }: ComponentProps<"input">) => (
  <input
    className={cn("h-11 w-full rounded-md border border-input bg-card px-3 text-base placeholder:text-muted-foreground", className)}
    {...props}
  />
);

export const Checkbox = ({ className, ...props }: ComponentProps<typeof CheckboxPrimitive.Root>) => (
  <CheckboxPrimitive.Root
    className={cn(
      "mt-0.5 flex size-5 shrink-0 cursor-pointer items-center justify-center rounded border border-input bg-card data-[state=checked]:border-primary data-[state=checked]:bg-primary data-[state=checked]:text-primary-foreground",
      className,
    )}
    {...props}
  >
    <CheckboxPrimitive.Indicator>
      <Check className="size-4" strokeWidth={3} aria-hidden />
    </CheckboxPrimitive.Indicator>
  </CheckboxPrimitive.Root>
);

export const Progress = ({ value, className, ...props }: ComponentProps<typeof ProgressPrimitive.Root> & { value: number }) => (
  <ProgressPrimitive.Root value={value} className={cn("h-1.5 w-full overflow-hidden rounded-full bg-muted", className)} {...props}>
    <ProgressPrimitive.Indicator className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${value}%` }} />
  </ProgressPrimitive.Root>
);

export const Select = ({ className, ...props }: ComponentProps<"select">) => (
  <select className={cn("h-11 rounded-md border border-input bg-card px-3 text-base", className)} {...props} />
);

/** Label, optional help and control. The control must use `id`. */
export function Field({ id, label, help, children, className }: { id: string; label: string; help?: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={className}>
      <label htmlFor={id} className="font-medium">{label}</label>
      {help && <p id={`${id}-help`} className="text-sm text-muted-foreground">{help}</p>}
      <div className="mt-1.5">{children}</div>
    </div>
  );
}
