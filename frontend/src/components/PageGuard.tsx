import { Component, type ErrorInfo, type ReactNode } from "react";

/** Keeps one broken page from blanking the whole app: the sidebar and other pages keep working, and this page shows
 *  a short message with a Try again button instead of a white screen. */
export class PageGuard extends Component<{ children: ReactNode; at: string }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidUpdate(prev: { at: string }) {
    if (prev.at !== this.props.at && this.state.error) this.setState({ error: null });  // moved to another page or tab
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Page error:", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="page" style={{ padding: 32, maxWidth: 640 }}>
        <h2>This page hit a problem</h2>
        <p className="muted">The rest of Burrow is fine. Try again, or pick another page from the sidebar.</p>
        <p className="muted small" style={{ fontFamily: "monospace" }}>{String(this.state.error.message || this.state.error).slice(0, 300)}</p>
        <button className="btn primary" onClick={() => this.setState({ error: null })}>Try again</button>
      </div>
    );
  }
}
