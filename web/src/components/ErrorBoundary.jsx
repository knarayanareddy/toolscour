import React from 'react';
import { AlertTriangle, RefreshCw } from 'lucide-react';

/**
 * Keeps a rendering error inside the panel that caused it.
 *
 * The 3D canvases and the stack sandbox do real work inside a render pass
 * (projection maths, geometry, engine calls). A throw in any of them used to
 * unmount the whole page — the catalog disappeared because the constellation
 * broke. Wrapping each panel means the worst case is a labelled, retryable
 * box while everything else keeps working.
 */
export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    // Kept in the console on purpose: there is no error service, and the
    // component stack is the only clue a user could paste into an issue.
    console.error(`[${this.props.label || 'panel'}] render failed`, error, info?.componentStack);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;

    return (
      <div className="bg-paper-200 border border-rose-500/40 rounded-2xl p-5 space-y-3" role="alert">
        <div className="flex items-center gap-2 text-rose-600 font-semibold text-sm">
          <AlertTriangle className="w-4 h-4" />
          <span>{this.props.label || 'This panel'} failed to render</span>
        </div>
        <p className="text-xs text-stone-600">
          The rest of the catalog is unaffected — the panel was isolated so one rendering
          error cannot take the page down.
        </p>
        <pre className="text-[10px] font-mono text-stone-500 bg-paper-100 border border-paper-300 rounded-lg p-2 overflow-auto max-h-24 whitespace-pre-wrap">
          {String(error?.message || error)}
        </pre>
        <button
          onClick={() => this.setState({ error: null })}
          className="px-3 py-1.5 bg-paper-100 hover:bg-paper-300 text-stone-800 rounded-lg text-xs font-semibold border border-paper-400 transition-colors inline-flex items-center gap-1.5"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Try again</span>
        </button>
      </div>
    );
  }
}
