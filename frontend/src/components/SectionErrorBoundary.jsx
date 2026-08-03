import { Component } from 'react'

export default class SectionErrorBoundary extends Component {
  state = { hasError: false, error: null }

  static getDerivedStateFromError(error) {
    return { hasError: true, error }
  }

  componentDidCatch(error, info) {
    console.error('Section error:', error, info)
  }

  render() {
    if (this.state.hasError) {
      const isChunkError = /Failed to fetch dynamically imported module|Loading chunk|ChunkLoadError/i.test(
        this.state.error?.message || ''
      )
      return (
        <div className="rounded-xl p-4 text-center" style={{ background: 'rgba(239,68,68,0.1)', border: '1px solid rgba(239,68,68,0.3)' }}>
          <p className="text-sm font-semibold" style={{ color: 'var(--text-primary)' }}>⚠️ This section encountered an error</p>
          <p className="mt-1 text-xs" style={{ color: 'var(--text-secondary)' }}>
            {isChunkError
              ? 'A new version of the app is available. Please reload to update.'
              : (this.state.error?.message || 'Unknown error')}
          </p>
          <button
            onClick={() => {
              if (isChunkError) {
                window.location.reload()
              } else {
                this.setState({ hasError: false, error: null })
              }
            }}
            className="mt-2 rounded-lg bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700"
          >
            {isChunkError ? '🔄 Reload Page' : 'Try Again'}
          </button>
        </div>
      )
    }
    return this.props.children
  }
}
