import { useState, useEffect } from 'react'
import { NavLink, Link, Outlet, useLocation } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import {
 FiHome,
 FiUser,
 FiBriefcase,
 FiSearch,
 FiActivity,
 FiCpu,
 FiAward,
 FiBook,
 FiMenu,
 FiX,
 FiSun,
 FiMoon,
 FiLogIn,
 FiLogOut,
 FiFilter,
} from 'react-icons/fi'
import { useTheme, THEMES } from '../lib/ThemeContext'
import { useAuth } from '../lib/AuthContext'
import LoginModal from './LoginModal'
import ChatWidget from './ChatWidget'
import InstallPrompt from './InstallPrompt'
import OnboardingWizard from './OnboardingWizard'
import usePageTitle from '../hooks/usePageTitle'
import { openConsentSettings } from '../lib/consent'
import {
 trackPageView, trackThemeChange,
 startPageTimer, endPageTimer,
 initScrollTracking, flushScrollDepth,
 bumpSessionEngagement, flushSessionEngagement,
} from '../lib/analytics'

const navItems = [
 { to: '/', label: 'Dashboard', icon: FiHome, hint: 'Overview of your portfolio value, returns, and quick actions.' },
 { to: '/profile', label: 'Profile', icon: FiUser, hint: 'Set your salary, risk appetite, goals, and monthly commitment.' },
 { to: '/portfolio', label: 'Portfolio', icon: FiBriefcase, hint: 'Add, edit, or import your mutual fund holdings.' },
 { to: '/explorer', label: 'Find & Compare', icon: FiSearch, hint: 'Search, explore, and compare any Indian mutual fund with detailed metrics.' },
 { to: '/analysis', label: 'Health Check', icon: FiActivity, hint: 'Deep dive — risk-return scatter, sector allocation, fund overlap, ML scores & optimization.', shine: true },
 { to: '/suggestions', label: 'AI Insights', icon: FiCpu, hint: 'AI & ML-powered rebalancing suggestions, fund picks, SIP optimization & goal tracking.', shine: true },
 { to: '/top-funds', label: 'Top Funds', icon: FiAward, hint: 'Peer-ranked mutual funds across 28 categories — with factors, warnings & confidence.' },
 { to: '/scoring-lab', label: 'Scoring Engine', icon: () => <span className="text-base leading-none">⚙️</span>, hint: 'See exactly how funds are scored — and set your own weights, filters & thresholds. Full transparency.' },
 { to: '/glossary', label: 'Learn', icon: FiBook, hint: 'MF basics, fund categories, and financial terms explained simply.' },
 { to: '/screener', label: 'Screener', icon: FiFilter, hint: 'Filter and screen mutual funds by returns, expense ratio, AUM & more.' },
 { to: '/tools', label: 'Tools', icon: () => <span className="text-base leading-none">🧮</span>, hint: 'SIP calculator, Direct vs Regular savings, tax calculator, exit load checker.' },
]

const SWATCH_COLORS = {
 indigo: '#6366f1',
 emerald: '#10b981',
 rose: '#f43f5e',
 pink: '#ec4899',
 amber: '#f59e0b',
 cyan: '#06b6d4',
 violet: '#8b5cf6',
 slate: '#64748b',
}

export default function Layout() {
 const [sidebarOpen, setSidebarOpen] = useState(false)
 const [mounted, setMounted] = useState(false)
 const [themeOpen, setThemeOpen] = useState(false)
 const [loginOpen, setLoginOpen] = useState(false)
 const [chatOpen, setChatOpen] = useState(false)
 const [profileMenuOpen, setProfileMenuOpen] = useState(false)
 const { colorTheme, setColorTheme, darkMode, setDarkMode } = useTheme()
 const { user, isGuest, logout, loading: authLoading } = useAuth()
 const location = useLocation()
 usePageTitle(location.pathname)

 useEffect(() => { setMounted(true) }, [])

 useEffect(() => {
  if (!sidebarOpen && !themeOpen && !profileMenuOpen) return undefined
  const closeMenus = (event) => {
   if (event.key === 'Escape') {
    setSidebarOpen(false)
    setThemeOpen(false)
    setProfileMenuOpen(false)
   }
  }
  window.addEventListener('keydown', closeMenus)
  return () => window.removeEventListener('keydown', closeMenus)
 }, [sidebarOpen, themeOpen, profileMenuOpen])

 // Track page views, time-on-page, and scroll depth on route change
 useEffect(() => {
 trackPageView(location.pathname, document.title)
 startPageTimer(location.pathname)
 initScrollTracking(location.pathname)
 bumpSessionEngagement()
 return () => {
 endPageTimer(location.pathname)
 flushScrollDepth()
 }
 }, [location.pathname])

 // Flush session engagement on tab close / navigate away
 useEffect(() => {
 const handleUnload = () => {
 endPageTimer(location.pathname)
 flushScrollDepth()
 flushSessionEngagement()
 }
 window.addEventListener('beforeunload', handleUnload)
 return () => window.removeEventListener('beforeunload', handleUnload)
 }, [location.pathname])

 // Show a clean loading state while auth is initializing (prevents glitch/flash)
 if (authLoading) {
 return (
 <div className="flex h-screen items-center justify-center" style={{ backgroundColor: 'var(--page-bg)' }}>
 <div className="text-center">
 <div className="mx-auto mb-3 h-8 w-8 animate-spin rounded-full border-2 border-indigo-200 border-t-indigo-600" />
 <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>Loading...</p>
 </div>
 </div>
 )
 }

 return (
 <div className="flex h-dvh min-h-0 overflow-hidden" style={{ backgroundColor: 'var(--page-bg)', color: 'var(--text-primary)' }}>
 {/* Mobile overlay */}
 {sidebarOpen && (
 <div
 className="fixed inset-0 z-20 bg-black/40 lg:hidden"
 onClick={() => setSidebarOpen(false)}
 />
 )}

 {/* Sidebar */}
 <aside
 className={`sidebar-shell fixed inset-y-0 left-0 z-30 h-dvh max-h-dvh w-64 text-white lg:static lg:translate-x-0 flex min-h-0 flex-col overflow-hidden ${
 mounted ? 'transition-transform duration-200' : ''
 } ${
 sidebarOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
 } ${
 !sidebarOpen ? 'pointer-events-none lg:pointer-events-auto' : ''
 }`}
 style={{
 backgroundColor: 'var(--sidebar-bg)',
 willChange: 'transform',
 ...(!mounted && !sidebarOpen ? { display: 'none' } : {}),
 }}
 ref={(el) => {
 // On lg+ screens, always show sidebar regardless of mounted
 if (el && !mounted && window.innerWidth >= 1024) {
 el.style.display = '';
 }
 }}
 >
 <div className="sidebar-brand flex h-16 items-center justify-between px-6 shrink-0">
 <div className="flex items-center gap-2.5">
 <img src="/conch.png" alt="Mutual Fund Assessor" className="w-9 h-9 dark:hidden" />
 <img src="/conch-light.png" alt="Mutual Fund Assessor" className="w-9 h-9 hidden dark:block" />
 </div>
 <button
 className="lg:hidden min-w-[44px] min-h-[44px] flex items-center justify-center"
 onClick={() => setSidebarOpen(false)}
 aria-label="Close navigation menu"
 >
 <FiX size={20} />
 </button>
 </div>

 <nav className="sidebar-nav mt-2 flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto px-3 pb-2" aria-label="Main navigation">
 {navItems.map(({ to, label, icon: Icon, hint, shine }) => (
 <NavLink
 key={to}
 to={to}
 end={to === '/'}
 onClick={() => setSidebarOpen(false)}
 className={({ isActive }) =>
 `sidebar-nav-link group relative flex shrink-0 items-center gap-3 rounded-lg px-4 py-3 text-sm font-medium transition-colors min-h-[44px]${shine ? ' nav-shine' : ''}`
 }
 style={({ isActive }) => ({
 backgroundColor: isActive ? 'var(--sidebar-active)' : 'transparent',
 color: isActive ? '#ffffff' : 'var(--nav-text)',
 })}
 onMouseEnter={(e) => {
 if (!e.currentTarget.style.backgroundColor || e.currentTarget.style.backgroundColor === 'transparent')
 e.currentTarget.style.backgroundColor = 'var(--sidebar-hover)'
 e.currentTarget.style.color = '#ffffff'
 }}
 onMouseLeave={(e) => {
 const isActive = e.currentTarget.getAttribute('aria-current') === 'page'
 if (!isActive) {
 e.currentTarget.style.backgroundColor = 'transparent'
 e.currentTarget.style.color = 'var(--nav-text)'
 }
 }}
 >
 <Icon size={18} />
 <span className="sidebar-nav-label leading-tight">{label}</span>
 {shine && <span className="nav-shine-bar" />}
 {hint && (
 <span className="pointer-events-none fixed z-50 ml-3 whitespace-normal opacity-0 transition-opacity duration-200 group-hover:opacity-100"
 style={{ left: '256px', transform: 'translateY(-50%)' }}>
 <span className="block w-56 rounded-lg px-3 py-2 text-xs font-normal leading-relaxed shadow-xl"
 style={{ backgroundColor: darkMode ? '#374151' : '#111827', color: '#f3f4f6' }}>
 {hint}
 </span>
 <span className="absolute right-full top-1/2 -translate-y-1/2 border-4 border-transparent"
 style={{ borderRightColor: darkMode ? '#374151' : '#111827' }} />
 </span>
 )}
 </NavLink>
 ))}
 </nav>

 {/* User auth + CTA */}
 <div className="sidebar-footer relative z-10 shrink-0 space-y-2.5 border-t px-3 pb-4 pt-3" style={{ borderColor: 'rgba(255,255,255,0.15)', backgroundColor: 'var(--sidebar-bg)' }}>
 {isGuest ? (
 <button
 onClick={() => setLoginOpen(true)}
 className="sidebar-auth-button w-full flex items-center justify-center gap-2 rounded-xl px-3 py-3 transition-colors hover:opacity-90 text-white font-semibold cursor-pointer"
 style={{ background: 'linear-gradient(135deg, #6366f1, #7c3aed)', fontSize: '13px' }}
 >
 <FiLogIn size={17} />
 Sign In to Save Data
 </button>
 ) : (
 <div className="flex items-center gap-2.5 rounded-xl px-3 py-2.5"
 style={{ background: 'rgba(99,102,241,0.15)', border: '1px solid rgba(139,92,246,0.3)' }}>
 <div className="w-8 h-8 rounded-full flex items-center justify-center text-white font-bold shrink-0"
 style={{ background: 'rgba(99,102,241,0.5)', fontSize: '14px' }}>
 {(user?.displayName || user?.email || 'U').charAt(0).toUpperCase()}
 </div>
 <div className="flex-1 min-w-0">
 <p className="font-semibold text-white truncate" style={{ fontSize: '13px' }}>{user?.displayName || user?.email || 'User'}</p>
 <p className="text-green-400 font-medium" style={{ fontSize: '11px' }}>Signed in</p>
 </div>
 <button onClick={logout} className="p-2 rounded-lg hover:bg-white/20 transition-colors" title="Sign out">
 <FiLogOut size={15} className="text-white" />
 </button>
 </div>
 )}
 <div className="relative">
 <a
 href="https://payments.cashfree.com/forms?code=mutualfundassessor"
 target="_blank"
 rel="noopener noreferrer"
 className="sidebar-support group flex items-center gap-3 rounded-xl px-3 py-3 transition-all hover:scale-[1.02] active:scale-[0.98] w-full cursor-pointer overflow-hidden relative support-gradient"
 style={{
 border: '1px solid rgba(255,255,255,0.2)',
 }}
 >
 <span className="text-xl leading-none shrink-0 relative">🌳</span>
 <div className="flex-1 min-w-0 text-left relative">
 <p className="font-bold text-white leading-tight" style={{ fontSize: '13px' }}>Support Us</p>
 <p className="sidebar-support-subtitle text-white/80 font-medium" style={{ fontSize: '10px' }}>Help keep servers running 🙏</p>
 </div>
 </a>
 </div>
 <div className="flex flex-wrap items-center justify-center gap-x-2 gap-y-1 pt-1 text-center" style={{ fontSize: '10px' }}>
 <Link to="/privacy" className="text-white/50 hover:text-white/80 transition-colors">Privacy</Link>
 <span className="text-white/25">·</span>
 <Link to="/terms" className="text-white/50 hover:text-white/80 transition-colors">Terms</Link>
 <span className="text-white/25">·</span>
 <button type="button" onClick={openConsentSettings} className="text-white/50 hover:text-white/80 transition-colors">Cookies</button>
 </div>
 </div>
 </aside>

 {/* Main content */}
 <div className="flex flex-1 flex-col min-w-0 overflow-hidden">
 {/* Top bar */}
 <header className="flex h-14 sm:h-16 items-center gap-2 sm:gap-4 border-b px-3 sm:px-6 shadow-sm"
 style={{ backgroundColor: 'var(--header-bg)', borderColor: 'var(--header-border)' }}>
 <button
 className="lg:hidden flex-shrink-0 min-w-[44px] min-h-[44px] flex items-center justify-center"
 onClick={() => setSidebarOpen(true)}
 aria-label="Open navigation menu"
 >
 <FiMenu size={22} />
 </button>
 <div className="flex items-center gap-1.5 sm:gap-2 flex-1 min-w-0">
 <img src="/conch.png" alt="Logo" className="w-6 h-6 sm:w-7 sm:h-7 lg:hidden flex-shrink-0 dark:hidden" />
 <img src="/conch-light.png" alt="Logo" className="w-6 h-6 sm:w-7 sm:h-7 lg:hidden flex-shrink-0 hidden dark:block" />
 <h2 className="text-sm sm:text-lg font-semibold truncate" style={{ color: 'var(--text-secondary)' }}>
 <span className="sm:hidden">MF Assessor</span>
 <span className="hidden sm:inline">Mutual Fund Assessor</span>
 </h2>
 </div>
 {/* Header auth button (mobile) */}
 {isGuest ? (
 <button
 onClick={() => setLoginOpen(true)}
 className="lg:hidden flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium bg-indigo-600 text-white hover:bg-indigo-700 transition-colors"
 >
 <FiLogIn size={14} />
 Sign In
 </button>
 ) : (
 <div className="lg:hidden flex items-center gap-2 relative">
 <button onClick={() => setProfileMenuOpen(!profileMenuOpen)} className="focus:outline-none" aria-label="User menu">
 {user?.photoURL ? (
 <img src={user.photoURL} alt="" className="w-7 h-7 rounded-full ring-2 ring-indigo-400 cursor-pointer" />
 ) : (
 <div className="w-7 h-7 rounded-full bg-indigo-500 flex items-center justify-center text-white text-xs font-bold cursor-pointer ring-2 ring-indigo-400">
 {(user?.displayName || user?.email || 'U').charAt(0).toUpperCase()}
 </div>
 )}
 </button>
 {profileMenuOpen && (
 <>
 <div className="fixed inset-0 z-40" onClick={() => setProfileMenuOpen(false)} />
 <div className="absolute right-0 top-full mt-2 z-50 w-56 rounded-xl shadow-xl border p-3 space-y-2"
 style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--header-border)' }}>
 <div className="flex items-center gap-2.5 pb-2 border-b" style={{ borderColor: 'var(--header-border)' }}>
 {user?.photoURL ? (
 <img src={user.photoURL} alt="" className="w-9 h-9 rounded-full" />
 ) : (
 <div className="w-9 h-9 rounded-full bg-indigo-500 flex items-center justify-center text-white text-sm font-bold">
 {(user?.displayName || 'U').charAt(0).toUpperCase()}
 </div>
 )}
 <div className="min-w-0">
 <p className="text-sm font-semibold truncate" style={{ color: 'var(--text-primary)' }}>{user?.displayName || 'User'}</p>
 <p className="text-xs truncate" style={{ color: 'var(--text-tertiary)' }}>{user?.email || ''}</p>
 </div>
 </div>
 <button
 onClick={() => { setProfileMenuOpen(false); logout(); }}
 className="w-full flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors"
 >
 <FiLogOut size={15} />
 Sign Out
 </button>
 <button
 onClick={() => { setProfileMenuOpen(false); logout().then(() => setLoginOpen(true)); }}
 className="w-full flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition-colors hover:bg-gray-100 dark:hover:bg-gray-700"
 style={{ color: 'var(--text-secondary)' }}
 >
 <FiLogIn size={15} />
 Switch Account
 </button>
 </div>
 </>
 )}
 </div>
 )}
 {/* Theme picker (expandable) */}
 <div className={`relative ${themeOpen ? 'z-50' : ''}`}>
 <button
 onClick={() => setThemeOpen(!themeOpen)}
 className="flex items-center gap-1.5 rounded-lg px-2.5 py-2 transition-colors hover:bg-gray-100 dark:hover:bg-gray-700"
 title="Theme settings"
 aria-expanded={themeOpen}
 aria-label="Theme settings"
 >
 <div className="w-4 h-4 rounded-full border-2" style={{ backgroundColor: SWATCH_COLORS[colorTheme] || '#6366f1', borderColor: 'var(--header-border)' }} />
 {darkMode ? <FiMoon size={16} style={{ color: 'var(--text-secondary)' }} /> : <FiSun size={16} style={{ color: 'var(--text-secondary)' }} />}
 </button>

 {themeOpen && (
 <>
 <div className="fixed inset-0 z-40" onClick={() => setThemeOpen(false)} />
 <div className="absolute right-0 top-full mt-2 z-50 w-56 rounded-xl shadow-xl border p-3 space-y-3"
 style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--header-border)' }}>
 {/* Dark mode toggle */}
 <div className="flex items-center justify-between">
 <span className="text-xs font-semibold" style={{ color: 'var(--text-secondary)' }}>Mode</span>
 <button
 onClick={() => setDarkMode(!darkMode)}
 className="flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition-colors hover:opacity-80"
 style={{ backgroundColor: 'var(--bg-secondary)', color: 'var(--text-primary)', border: '1px solid var(--border-primary)' }}
 >
 {darkMode ? <FiSun size={12} /> : <FiMoon size={12} />}
 {darkMode ? 'Light' : 'Dark'}
 </button>
 </div>
 {/* Color swatches */}
 <div>
 <span className="text-xs font-semibold block mb-2" style={{ color: 'var(--text-secondary)' }}>Accent</span>
 <div className="flex items-center gap-2 flex-wrap">
 {Object.entries(SWATCH_COLORS).map(([key, color]) => (
 <button
 key={key}
 onClick={() => setColorTheme(key)}
 className={`w-7 h-7 rounded-full transition-all ${
 colorTheme === key ? 'ring-2 ring-offset-2 scale-110' : 'hover:scale-110 opacity-70 hover:opacity-100'
 }`}
 style={{
 backgroundColor: color,
 ringColor: color,
 ringOffsetColor: 'var(--card-bg)',
 }}
 title={THEMES[key]?.label || key}
 />
 ))}
 </div>
 </div>
 </div>
 </>
 )}
 </div>
 </header>

 <main className="flex-1 overflow-y-auto px-3 pt-3 pb-6 sm:px-6 sm:pt-6">
 <InstallPrompt />
 <AnimatePresence mode="wait">
 <motion.div
 key={location.pathname}
 initial={{ opacity: 0, y: 8 }}
 animate={{ opacity: 1, y: 0 }}
 exit={{ opacity: 0, y: -8 }}
 transition={{ duration: 0.2, ease: 'easeOut' }}
 >
 <Outlet />
 </motion.div>
 </AnimatePresence>
 </main>
 </div>

 {/* Login Modal */}
 <LoginModal isOpen={loginOpen} onClose={() => setLoginOpen(false)} />

 {/* AI Chat Widget */}
 <ChatWidget />

 {/* First-run onboarding (self-gating: only shows for new users) */}
 <OnboardingWizard />
 </div>
 )
}
