import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { lazy, Suspense } from 'react'
import { ThemeProvider } from './lib/ThemeContext'
import { AuthProvider } from './lib/AuthContext'
import { ToastProvider } from './lib/ToastContext'
import ErrorBoundary from './components/ErrorBoundary'
import SectionErrorBoundary from './components/SectionErrorBoundary'
import Layout from './components/Layout'
import ConsentBanner from './components/ConsentBanner'
import { CATEGORY_PAGES } from './data/categoryPages'

// Route-based code splitting — lazy load all pages
const Dashboard = lazy(() => import('./pages/Dashboard'))
const Profile = lazy(() => import('./pages/Profile'))
const Portfolio = lazy(() => import('./pages/Portfolio'))
const Explorer = lazy(() => import('./pages/Explorer'))
const Analysis = lazy(() => import('./pages/Analysis'))
const Suggestions = lazy(() => import('./pages/Suggestions'))
const TopFunds = lazy(() => import('./pages/TopFunds'))
const Glossary = lazy(() => import('./pages/Glossary'))
const Compare = lazy(() => import('./pages/Compare'))
const Screener = lazy(() => import('./pages/Screener'))
const Tools = lazy(() => import('./pages/Tools'))
const ScoringLab = lazy(() => import('./pages/ScoringLab'))
const SipCalculator = lazy(() => import('./pages/SipCalculator'))
const BestElssFunds = lazy(() => import('./pages/BestElssFunds'))
const BestCategoryFunds = lazy(() => import('./pages/BestCategoryFunds'))
const MutualFundBasics = lazy(() => import('./pages/MutualFundBasics'))
const HowWeScore = lazy(() => import('./pages/HowWeScore'))
const PrivacyPolicy = lazy(() => import('./pages/PrivacyPolicy'))
const Terms = lazy(() => import('./pages/Terms'))

function PageLoader() {
  return (
    <div className="flex items-center justify-center py-20">
      <div className="flex flex-col items-center gap-3">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-indigo-200 border-t-indigo-600" />
        <p className="text-sm text-gray-500">Loading…</p>
      </div>
    </div>
  )
}

function Lazy({ children }) {
  return <SectionErrorBoundary><Suspense fallback={<PageLoader />}>{children}</Suspense></SectionErrorBoundary>
}

function App() {
  return (
    <ErrorBoundary>
      <ThemeProvider>
        <AuthProvider>
          <ToastProvider>
            <BrowserRouter>
            <Routes>
              <Route element={<Layout />}>
                <Route path="/" element={<Lazy><Dashboard /></Lazy>} />
                <Route path="/profile" element={<Lazy><Profile /></Lazy>} />
                <Route path="/portfolio" element={<Lazy><Portfolio /></Lazy>} />
                <Route path="/explorer" element={<Lazy><Explorer /></Lazy>} />
                <Route path="/fund/:code" element={<Lazy><Explorer /></Lazy>} />
                <Route path="/analysis" element={<Lazy><Analysis /></Lazy>} />
                <Route path="/suggestions" element={<Lazy><Suggestions /></Lazy>} />
                <Route path="/top-funds" element={<Lazy><TopFunds /></Lazy>} />
                <Route path="/glossary" element={<Lazy><Glossary /></Lazy>} />
                <Route path="/compare" element={<Lazy><Compare /></Lazy>} />
                <Route path="/screener" element={<Lazy><Screener /></Lazy>} />
                <Route path="/tools" element={<Lazy><Tools /></Lazy>} />
                <Route path="/scoring-lab" element={<Lazy><ScoringLab /></Lazy>} />
                <Route path="/sip-calculator" element={<Lazy><SipCalculator /></Lazy>} />
                <Route path="/best-elss-funds" element={<Lazy><BestElssFunds /></Lazy>} />
                {CATEGORY_PAGES.map(c => (
                  <Route
                    key={c.slug}
                    path={`/best-${c.slug}-funds`}
                    element={<Lazy><BestCategoryFunds slug={c.slug} /></Lazy>}
                  />
                ))}
                <Route path="/mutual-fund-basics" element={<Lazy><MutualFundBasics /></Lazy>} />
                <Route path="/how-we-score" element={<Lazy><HowWeScore /></Lazy>} />
                <Route path="/privacy" element={<Lazy><PrivacyPolicy /></Lazy>} />
                <Route path="/terms" element={<Lazy><Terms /></Lazy>} />
              </Route>
            </Routes>
            <ConsentBanner />
          </BrowserRouter>
          </ToastProvider>
        </AuthProvider>
      </ThemeProvider>
    </ErrorBoundary>
  )
}

export default App
