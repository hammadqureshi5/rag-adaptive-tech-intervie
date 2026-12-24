import { TriangleAlert } from "lucide-react";
import { Component, type ReactNode } from "react";
import { Shell } from "@/components/Shell";
import { StatusMessage } from "@/components/StatusMessage";
import { Button } from "@/components/ui/button";

/** Replaces a blank page when something in the interface breaks. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <Shell>
        <StatusMessage icon={TriangleAlert} title="This page stopped working" action={<Button onClick={() => window.location.reload()}>Reload the page</Button>}>
          Your saved work is not affected. If you are in an interview, reloading brings you back to the same question.
        </StatusMessage>
      </Shell>
    );
  }
}
