import { useEffect } from 'react'
import { CATEGORY_PAGES } from '../data/categoryPages'

const BASE_TITLE = 'Mutual Fund Assessor'

const PAGE_TITLES = {
  '/': `${BASE_TITLE} — AI-Powered Portfolio Analysis for Indian Investors`,
  '/portfolio': `My Portfolio — ${BASE_TITLE}`,
  '/analysis': `Health Check — ${BASE_TITLE}`,
  '/explorer': `Find Funds — ${BASE_TITLE}`,
  '/top-funds': `Top Rated Funds — ${BASE_TITLE}`,
  '/suggestions': `AI Insights — ${BASE_TITLE}`,
  '/glossary': `Learn — ${BASE_TITLE}`,
  '/profile': `My Profile — ${BASE_TITLE}`,
  '/sip-calculator': `SIP Calculator — ${BASE_TITLE}`,
  '/best-elss-funds': `Best ELSS Funds 2026 — ${BASE_TITLE}`,
  '/mutual-fund-basics': `Mutual Fund Basics — ${BASE_TITLE}`,
  '/how-we-score': `How We Score Funds — ${BASE_TITLE}`,
  '/privacy': `Privacy Policy — ${BASE_TITLE}`,
  '/terms': `Terms of Use — ${BASE_TITLE}`,
  ...Object.fromEntries(
    CATEGORY_PAGES.map(c => [`/best-${c.slug}-funds`, `Best ${c.name} Funds 2026 — ${BASE_TITLE}`])
  ),
}

export function usePageTitle(path) {
  useEffect(() => {
    document.title = PAGE_TITLES[path] || BASE_TITLE
    return () => { document.title = BASE_TITLE }
  }, [path])
}

export default usePageTitle
