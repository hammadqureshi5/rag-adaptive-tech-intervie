import { Moon, Sun } from "lucide-react";
import { useState, type ReactNode } from "react";
import { SkipLink } from "@/components/SkipLink";
import { Button } from "@/components/ui/button";

export function ThemeToggle() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  const toggle = () => {
    document.documentElement.classList.toggle("dark", !dark);
    try {
      localStorage.setItem("theme", dark ? "light" : "dark");
    } catch {
      // Storage can be blocked; the choice then lasts until the page closes.
    }
    setDark(!dark);
  };
  return (
    <Button variant="ghost" size="icon" onClick={toggle} aria-label={dark ? "Use light mode" : "Use dark mode"}>
      {dark ? <Sun aria-hidden /> : <Moon aria-hidden />}
    </Button>
  );
}

export function Shell({ title, actions, children }: { title?: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col">
      <SkipLink />
      <header className="border-b bg-card">
        <div className="mx-auto flex h-14 max-w-3xl items-center gap-2 px-4">
          <p className="min-w-0 flex-1 truncate font-medium">{title ?? "Technical interview"}</p>
          {actions}
          <ThemeToggle />
        </div>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto w-full max-w-3xl flex-1 px-4 py-8 sm:py-12">{children}</main>
    </div>
  );
}
