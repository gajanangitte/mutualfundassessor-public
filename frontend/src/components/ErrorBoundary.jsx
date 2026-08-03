import { Component } from 'react'

export default class ErrorBoundary extends Component {
  state = { hasError: false, error: null }

  static getDerivedStateFromError(error) {
    return { hasError: true, error }
  }

  componentDidCatch(error, info) {
    // Report to Sentry in production
    try {
      const Sentry = require('@sentry/react')
      Sentry.captureException(error, { extra: { componentStack: info?.componentStack } })
    } catch {}
  }

  render() {
    if (this.state.hasError) {
      // Section-level error boundary (inline, doesn't crash the whole page)
      if (this.props.section) {
        return (
          <div className="rounded-lg p-4 my-4" style={{ background: 'rgba(239,68,68,0.1)', border: '1px solid rgba(239,68,68,0.3)' }}>
            <div className="flex items-center gap-2 mb-2">
              <span className="text-red-500">⚠️</span>
              <span className="font-semibold text-sm" style={{ color: 'var(--text-primary)' }}>
                {this.props.section} failed to load
              </span>
            </div>
            <button
              onClick={() => this.setState({ hasError: false, error: null })}
              className="text-xs px-3 py-1 rounded font-medium" style={{ background: 'rgba(239,68,68,0.15)', color: 'var(--text-primary)' }}
            >
              Retry
            </button>
          </div>
        )
      }
      // Full-page error boundary
      return (
        <div className="flex h-screen items-center justify-center" style={{ backgroundColor: 'var(--page-bg)' }}>
          <div className="max-w-md rounded-2xl p-8 text-center shadow-lg" style={{ backgroundColor: 'var(--card-bg)', border: '1px solid rgba(239,68,68,0.3)' }}>
            <span className="text-5xl">⚠️</span>
            <h1 className="mt-4 text-2xl font-bold" style={{ color: 'var(--text-primary)' }}>Something went wrong</h1>
            <p className="mt-2 text-sm" style={{ color: 'var(--text-secondary)' }}>
              An unexpected error occurred. Please refresh the page to try again.
            </p>
            <button
              onClick={() => window.location.reload()}
              className="mt-5 rounded-lg bg-indigo-600 px-6 py-2.5 text-sm font-semibold text-white shadow hover:bg-indigo-700"
            >
              Refresh Page
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
