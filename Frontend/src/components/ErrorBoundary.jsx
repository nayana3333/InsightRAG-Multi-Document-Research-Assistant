import { Component } from "react";

/** Last line of defence: a render crash shows a recoverable screen instead of a blank page. */
export default class ErrorBoundary extends Component {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error, info) {
    console.error("UI crashed:", error, info.componentStack);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div role="alert" className="grid min-h-[100dvh] place-items-center bg-[#080b10] px-6 text-center text-white">
        <div className="max-w-sm">
          <h1 className="text-2xl font-semibold tracking-tight">Something went wrong</h1>
          <p className="mt-3 text-sm leading-6 text-gray-400">
            The page hit an unexpected error. Your documents and chats are safe — reload to continue.
          </p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="mt-6 rounded-xl bg-blue-600 px-5 py-3 text-sm font-semibold hover:bg-blue-500"
          >
            Reload
          </button>
        </div>
      </div>
    );
  }
}
