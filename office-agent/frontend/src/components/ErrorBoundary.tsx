import { Component, type ErrorInfo, type ReactNode } from "react";
import { copy } from "../lib/onboardingCopy";
import { ProblemReportButton } from "./problemReport";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

/** Root-level safety net: without it an uncaught render error anywhere in the tree unmounts the whole
 * app and leaves a blank page, with nothing but a console line to say why. */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("[ErrorBoundary]", error, info.componentStack);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
        <div className="text-sm font-medium">{copy("renderFailed")}</div>
        <div className="max-w-md break-words text-xs text-[var(--muted)]">{error.message}</div>
        <button
          type="button"
          className="rounded-md bg-[var(--accent)] px-3 py-1.5 text-sm text-[var(--accent-fg)]"
          onClick={() => window.location.reload()}
        >
          {copy("reload")}
        </button>
        <ProblemReportButton check crash={{ name: String(error.name), stack: String(error.stack ?? "") }} />
      </div>
    );
  }
}
