import { Component, type ReactNode } from "react";
import { ErrorState } from "../components/ui/ErrorState";
import { Button } from "../components/ui/Button";

interface State {
  failed: boolean;
}

/** Catches a render failure so one broken part does not blank the whole page. */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="p-6">
        <ErrorState
          title="This page could not be shown."
          detail="Reload the page. Your access key stays in this tab."
          action={<Button onClick={() => window.location.reload()}>Reload</Button>}
        />
      </div>
    );
  }
}
