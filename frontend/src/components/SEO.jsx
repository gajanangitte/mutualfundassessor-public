import { Helmet } from 'react-helmet-async'

const BASE_URL = 'https://mutualfundassessor.web.app'
const OG_IMAGE = `${BASE_URL}/og-image.png`
const LAST_MODIFIED = '2026-04-05'

const PAGE_SEO = {
  '/': {
    title: 'Mutual Fund Assessor — Free AI-Powered Mutual Fund Analysis & Portfolio Tracker for India',
    description: 'Free AI-powered mutual fund analysis tool for Indian investors. Compare 3,700+ funds, track your portfolio, get ML-scored ratings, SIP recommendations, and find the best mutual funds across 28 categories.',
    keywords: 'mutual fund analysis, mutual fund assessor, best mutual funds India 2026, portfolio tracker, SIP calculator, mutual fund comparison tool, fund ratings India, AI portfolio advisor, mutual fund screener, top mutual funds, best ai for mutual fund analysis, compare mutual funds, mutual fund review tool, mutual fund assessment',
    type: 'website',
  },
  '/portfolio': {
    title: 'Portfolio Tracker — Manage Your Mutual Fund Holdings | MF Assessor',
    description: 'Track your mutual fund portfolio with real-time NAV updates, XIRR calculations, and performance snapshots. Import from Groww, Zerodha, Kuvera, or CAS statements.',
    keywords: 'portfolio tracker, mutual fund holdings, NAV tracking, XIRR calculator, Groww import, Zerodha import, mutual fund portfolio manager',
    type: 'website',
  },
  '/explorer': {
    title: 'Fund Explorer — Search & Compare 3,700+ Indian Mutual Funds | MF Assessor',
    description: 'Search, filter, and compare over 3,700 Indian mutual funds. View detailed NAV history, returns, risk metrics, expense ratios, and AI-powered fund assessments.',
    keywords: 'mutual fund search, fund comparison, NAV history, expense ratio, fund explorer, scheme search, AMFI mutual funds, compare mutual funds India',
    type: 'website',
  },
  '/analysis': {
    title: 'Portfolio Analysis — AI Health Check for Your Mutual Funds | MF Assessor',
    description: 'Get a comprehensive AI-powered health check of your mutual fund portfolio. Diversification score, sector analysis, risk-return profile, VaR, stress testing, and market regime detection.',
    keywords: 'portfolio analysis, diversification score, sector allocation, risk return, VaR, stress test, market regime, portfolio health check India',
    type: 'website',
  },
  '/suggestions': {
    title: 'AI Insights — ML-Powered Fund Suggestions & SIP Optimization | MF Assessor',
    description: 'Get personalized mutual fund recommendations powered by machine learning. Optimal SIP allocation, rebalancing advice, behavioral insights, tax optimization, and top fund picks across 28 categories.',
    keywords: 'fund recommendations, SIP optimization, rebalancing, mutual fund suggestions, ML scoring, top funds, tax optimization mutual funds',
    type: 'website',
  },
  '/top-funds': {
    title: 'Top Funds — Peer-Ranked Mutual Funds Across 28 Categories | MF Assessor',
    description: 'Compare mutual funds in India using category-relative quality scores, peer tiers, factor coverage, confidence, and warnings across 28 categories.',
    keywords: 'best mutual funds India, top funds 2026, large cap funds, mid cap funds, small cap funds, ELSS funds, index funds, peer ranked mutual funds',
    type: 'website',
  },
  '/glossary': {
    title: 'Learn — Mutual Fund Basics, Categories & Key Terms | MF Assessor',
    description: 'Learn essential mutual fund and investment terms with interactive charts and examples. Understand NAV, XIRR, CAGR, Sharpe Ratio, SIP, SWP, expense ratio, alpha, beta, and more.',
    keywords: 'mutual fund glossary, investment terms, NAV meaning, XIRR explained, CAGR calculator, Sharpe ratio, SIP explained, financial literacy India',
    type: 'article',
  },
  '/profile': {
    title: 'Your Profile — Financial Goals & Risk Settings | MF Assessor',
    description: 'Set your financial profile, risk tolerance, investment goals, and monthly commitment to get personalized mutual fund recommendations tailored for Indian investors.',
    keywords: 'investment profile, risk tolerance, financial goals, SIP amount, investor profile, mutual fund goals India',
    type: 'website',
  },
  '/compare': {
    title: 'Compare Mutual Funds Side by Side — Returns, Risk & Costs | MF Assessor',
    description: 'Compare 2-5 mutual funds side by side. Analyze returns, risk metrics, expense ratios, AUM, Sharpe ratio, and more for 3,700+ Indian mutual funds.',
    keywords: 'compare mutual funds, mutual fund comparison tool, side by side comparison, fund comparison India, compare returns, compare expense ratio',
    type: 'website',
  },
  '/screener': {
    title: 'Mutual Fund Screener — Filter & Find Best Funds by Returns, Risk & More | MF Assessor',
    description: 'Screen and filter 3,700+ Indian mutual funds by category, returns, expense ratio, AUM, Sharpe ratio, and more. Find the best funds matching your criteria.',
    keywords: 'mutual fund screener, fund filter, screen mutual funds India, filter by returns, best funds screener, mutual fund search tool',
    type: 'website',
  },
  '/sip-calculator': {
    title: 'SIP Calculator — Plan Your Monthly Investment Returns | MF Assessor',
    description: 'Free SIP calculator for Indian mutual funds. See how a monthly SIP grows over 10, 20, or 30 years with step-up increases and the power of compounding.',
    keywords: 'SIP calculator India, mutual fund SIP calculator, monthly investment calculator, SIP returns calculator, compounding calculator, SIP growth projector',
    type: 'website',
  },
  '/best-elss-funds': {
    title: 'Best ELSS Tax Saving Mutual Funds 2026 — Top Picks & Comparison | MF Assessor',
    description: 'Compare the best ELSS tax saving mutual funds in India for 2026. Save up to ₹46,800 in taxes under Section 80C. Returns, risk analysis, and expert picks.',
    keywords: 'best ELSS funds 2026, tax saving mutual funds India, ELSS comparison, section 80C mutual funds, top ELSS returns, tax saving investment, ELSS SIP',
    type: 'article',
  },
  '/mutual-fund-basics': {
    title: 'Mutual Fund Basics for Beginners — Complete Guide India 2026 | MF Assessor',
    description: 'Learn mutual fund investing from scratch. NAV, SIP, ELSS, direct vs regular, risk types, and how to start investing with just ₹500/month. Beginner-friendly guide.',
    keywords: 'mutual fund basics India, beginner guide mutual funds, how to invest in mutual funds, mutual fund for beginners, SIP for beginners, NAV explained, ELSS explained',
    type: 'article',
  },
  '/how-we-score': {
    title: 'How We Score Mutual Funds — Our Transparent /10 Rating Methodology | MF Assessor',
    description: 'The exact, open methodology behind every mutual fund score at Mutual Fund Assessor. Six factors, category-aware weights, peer-relative ranking, and verdict bands. Free and fully transparent.',
    keywords: 'mutual fund scoring methodology, how mutual funds are rated India, fund rating explained, mutual fund score out of 10, peer ranked mutual funds, transparent fund scoring, mutual fund analysis methodology',
    type: 'article',
  },
  '/privacy': {
    title: 'Privacy Policy — How Mutual Fund Assessor Protects Your Data | DPDP Compliant',
    description: 'How Mutual Fund Assessor collects, uses, and protects your personal data under India\'s Digital Personal Data Protection Act, 2023. Your rights, our processors, retention, and grievance contact.',
    keywords: 'privacy policy, DPDP Act 2023, data protection India, mutual fund assessor privacy, personal data rights, grievance officer',
    type: 'website',
  },
  '/terms': {
    title: 'Terms of Use — Mutual Fund Assessor',
    description: 'The terms governing your use of Mutual Fund Assessor, a free educational mutual fund research tool for India. Not investment advice. 18+.',
    keywords: 'terms of use, mutual fund assessor terms, educational tool disclaimer, not investment advice India',
    type: 'website',
  },
}

export default function SEO({ path, meta }) {
  const seo = meta || PAGE_SEO[path] || PAGE_SEO['/']
  const url = `${BASE_URL}${path}`

  return (
    <Helmet>
      <title>{seo.title}</title>
      <meta name="description" content={seo.description} />
      <meta name="keywords" content={seo.keywords} />
      <link rel="canonical" href={url} />

      {/* Freshness signals */}
      <meta property="article:modified_time" content={`${LAST_MODIFIED}T00:00:00+05:30`} />
      <meta name="revised" content={LAST_MODIFIED} />

      {/* Open Graph */}
      <meta property="og:type" content={seo.type} />
      <meta property="og:url" content={url} />
      <meta property="og:title" content={seo.title} />
      <meta property="og:description" content={seo.description} />
      <meta property="og:image" content={OG_IMAGE} />
      <meta property="og:image:width" content="1200" />
      <meta property="og:image:height" content="630" />
      <meta property="og:image:alt" content={seo.title} />
      <meta property="og:site_name" content="Mutual Fund Assessor" />
      <meta property="og:locale" content="en_IN" />
      <meta property="og:locale:alternate" content="en_US" />

      {/* Twitter */}
      <meta name="twitter:card" content="summary_large_image" />
      <meta name="twitter:title" content={seo.title} />
      <meta name="twitter:description" content={seo.description} />
      <meta name="twitter:image" content={OG_IMAGE} />
      <meta name="twitter:image:alt" content={seo.title} />

      {/* Geo targeting for India */}
      <meta name="geo.region" content="IN" />
      <meta name="geo.placename" content="India" />
      <meta name="ICBM" content="20.5937, 78.9629" />
    </Helmet>
  )
}
