import { Component, type ReactNode } from "react";

export class RouteErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;

    return (
      <div role="alert" className="space-y-3 rounded-xl border border-zinc-700 bg-zinc-900 p-5">
        <p className="text-sm text-zinc-200">This page could not load. Reload to try again.</p>
        <button type="button" className="rounded-lg bg-indigo-600 px-3 py-2 text-sm text-white" onClick={() => window.location.reload()}>
          Reload page
        </button>
      </div>
    );
  }
}
