import { useState, useCallback } from 'react'

/**
 * useState that persists to sessionStorage so data survives tab switches.
 * Only serializable values (objects, arrays, strings, numbers, booleans, null).
 * An optional scope keeps user-owned data isolated when account identity changes.
 */
export function useSessionState(key, initialValue, scope = '') {
  const storageKey = scope ? `${key}:${scope}` : key
  const readStoredValue = useCallback(() => {
    try {
      const stored = sessionStorage.getItem(storageKey)
      return stored !== null ? JSON.parse(stored) : initialValue
    } catch {
      return initialValue
    }
  }, [initialValue, storageKey])
  const [state, setState] = useState(() => ({
    storageKey,
    value: readStoredValue(),
  }))

  const set = useCallback((v) => {
    setState((prev) => {
      const previousValue = prev.storageKey === storageKey ? prev.value : readStoredValue()
      const next = typeof v === 'function' ? v(previousValue) : v
      try {
        if (next === null || next === undefined) {
          sessionStorage.removeItem(storageKey)
        } else {
          sessionStorage.setItem(storageKey, JSON.stringify(next))
        }
      } catch { /* quota exceeded — degrade gracefully */ }
      return { storageKey, value: next }
    })
  }, [readStoredValue, storageKey])

  const value = state.storageKey === storageKey ? state.value : readStoredValue()
  return [value, set]
}
