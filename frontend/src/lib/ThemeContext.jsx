import { createContext, useContext, useState, useEffect } from 'react'

const THEMES = {
  indigo:  { label: 'Indigo',  sidebar: '#312e81', sidebarHover: '#3730a3', sidebarActive: '#4338ca', accent: '#6366f1', accentLight: '#e0e7ff', navText: '#c7d2fe' },
  emerald: { label: 'Emerald', sidebar: '#064e3b', sidebarHover: '#065f46', sidebarActive: '#047857', accent: '#10b981', accentLight: '#d1fae5', navText: '#a7f3d0' },
  rose:    { label: 'Rose',    sidebar: '#4c0519', sidebarHover: '#881337', sidebarActive: '#be123c', accent: '#f43f5e', accentLight: '#ffe4e6', navText: '#fecdd3' },
  amber:   { label: 'Amber',   sidebar: '#451a03', sidebarHover: '#78350f', sidebarActive: '#b45309', accent: '#f59e0b', accentLight: '#fef3c7', navText: '#fde68a' },
  cyan:    { label: 'Cyan',    sidebar: '#083344', sidebarHover: '#155e75', sidebarActive: '#0891b2', accent: '#06b6d4', accentLight: '#cffafe', navText: '#a5f3fc' },
  violet:  { label: 'Violet',  sidebar: '#2e1065', sidebarHover: '#4c1d95', sidebarActive: '#6d28d9', accent: '#8b5cf6', accentLight: '#ede9fe', navText: '#c4b5fd' },
  pink:    { label: 'Pink',    sidebar: '#831843', sidebarHover: '#9d174d', sidebarActive: '#be185d', accent: '#ec4899', accentLight: '#fce7f3', navText: '#fbcfe8' },
  slate:   { label: 'Slate',   sidebar: '#0f172a', sidebarHover: '#1e293b', sidebarActive: '#334155', accent: '#64748b', accentLight: '#f1f5f9', navText: '#cbd5e1' },
}

const ThemeContext = createContext()

export function ThemeProvider({ children }) {
  const [colorTheme, setColorTheme] = useState(() => localStorage.getItem('mf_color_theme') || 'indigo')
  const [darkMode, setDarkMode] = useState(() => {
    const stored = localStorage.getItem('mf_dark_mode')
    return stored !== null ? stored === 'true' : true  // Default dark
  })

  useEffect(() => {
    const theme = THEMES[colorTheme] || THEMES.indigo
    const root = document.documentElement

    // Set CSS custom properties
    root.style.setProperty('--sidebar-bg', theme.sidebar)
    root.style.setProperty('--sidebar-hover', theme.sidebarHover)
    root.style.setProperty('--sidebar-active', theme.sidebarActive)
    root.style.setProperty('--accent', theme.accent)
    root.style.setProperty('--accent-light', theme.accentLight)
    root.style.setProperty('--nav-text', theme.navText)

    // Dark mode
    if (darkMode) {
      root.classList.add('dark')
      root.style.setProperty('--page-bg', '#111827')
      root.style.setProperty('--card-bg', '#1f2937')
      root.style.setProperty('--card-border', '#374151')
      root.style.setProperty('--border-primary', '#374151')
      root.style.setProperty('--text-primary', '#f9fafb')
      root.style.setProperty('--text-secondary', '#d1d5db')
      root.style.setProperty('--text-tertiary', '#9ca3af')
      root.style.setProperty('--text-muted', '#9ca3af')
      root.style.setProperty('--header-bg', '#1f2937')
      root.style.setProperty('--header-border', '#374151')
    } else {
      root.classList.remove('dark')
      root.style.setProperty('--page-bg', '#f9fafb')
      root.style.setProperty('--card-bg', '#ffffff')
      root.style.setProperty('--card-border', '#e5e7eb')
      root.style.setProperty('--border-primary', '#e5e7eb')
      root.style.setProperty('--text-primary', '#1f2937')
      root.style.setProperty('--text-secondary', '#4b5563')
      root.style.setProperty('--text-tertiary', '#6b7280')
      root.style.setProperty('--text-muted', '#9ca3af')
      root.style.setProperty('--header-bg', '#ffffff')
      root.style.setProperty('--header-border', '#e5e7eb')
    }

    localStorage.setItem('mf_color_theme', colorTheme)
    localStorage.setItem('mf_dark_mode', String(darkMode))
  }, [colorTheme, darkMode])

  return (
    <ThemeContext.Provider value={{ colorTheme, setColorTheme, darkMode, setDarkMode, themes: THEMES }}>
      {children}
    </ThemeContext.Provider>
  )
}

export function useTheme() {
  return useContext(ThemeContext)
}

export { THEMES }
