/**
 * Post-build script: generates per-route HTML files with unique meta tags,
 * per-route BreadcrumbList JSON-LD, hreflang tags, and an auto-generated sitemap.xml.
 *
 * Run after `vite build`: node scripts/generate-seo-pages.mjs
 */

import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'fs'
import { join, dirname } from 'path'
import { fileURLToPath } from 'url'
import { CATEGORY_PAGES } from '../src/data/categoryPages.js'

const __dirname = dirname(fileURLToPath(import.meta.url))
const DIST = join(__dirname, '..', 'dist')
const BASE_URL = 'https://mutualfundassessor.web.app'
const TODAY = new Date().toISOString().split('T')[0]

const PAGES = {
  '/portfolio': {
    title: 'Portfolio Tracker — Manage Your Mutual Fund Holdings | MF Assessor',
    description: 'Track your mutual fund portfolio with real-time NAV updates, XIRR calculations, and performance snapshots. Import from Groww, Zerodha, Kuvera, or CAS statements.',
    ogTitle: 'Portfolio Tracker — Mutual Fund Holdings Manager',
    ogDescription: 'Track holdings, calculate XIRR, import from Groww/Zerodha/Kuvera. Real-time NAV updates and performance snapshots.',
    keywords: 'portfolio tracker, mutual fund holdings, NAV tracking, XIRR calculator, Groww import, Zerodha import, portfolio manager India, mutual fund portfolio tracker',
    h1: 'Portfolio Tracker — Manage Your Mutual Fund Holdings',
    noscriptBody: 'Track your mutual fund portfolio with real-time NAV updates, XIRR calculations, and performance snapshots. Import holdings from Groww, Zerodha, Kuvera, or CAS PDF statements.',
    noscriptLinks: [
      { href: '/analysis', text: 'Analyze your portfolio →' },
      { href: '/suggestions', text: 'Get fund recommendations →' },
      { href: '/explorer', text: 'Search mutual funds →' },
    ],
    breadcrumbName: 'Portfolio Tracker',
    breadcrumbPosition: 2,
    sitemapPriority: '0.9',
    sitemapChangefreq: 'daily',
    schemaType: 'WebPage',
    schemaExtra: {
      "mainContentOfPage": { "@type": "WebPageElement", "description": "Portfolio management dashboard with XIRR tracking, NAV updates, and holdings import" },
      "significantLink": ["https://mutualfundassessor.web.app/analysis", "https://mutualfundassessor.web.app/suggestions"]
    },
  },
  '/explorer': {
    title: 'Fund Explorer — Search & Compare 3,700+ Indian Mutual Funds | MF Assessor',
    description: 'Search, filter, and compare over 3,700 Indian mutual funds. View detailed NAV history, returns, risk metrics, expense ratios, and AI-powered fund assessments.',
    ogTitle: 'Fund Explorer — Search 3,700+ Indian Mutual Funds',
    ogDescription: 'Search, filter, compare mutual funds. NAV history, returns, risk metrics, expense ratios, and AI assessments.',
    keywords: 'mutual fund search, fund comparison, NAV history, expense ratio, fund explorer, scheme search, AMFI funds, compare mutual funds India',
    h1: 'Fund Explorer — Search & Compare 3,700+ Indian Mutual Funds',
    noscriptBody: 'Search, filter, and compare over 3,700 Indian mutual funds listed on AMFI. View detailed NAV history, rolling returns, risk metrics, expense ratios, sector allocations, and AI-powered fund assessments.',
    noscriptLinks: [
      { href: '/top-funds', text: 'View top-ranked funds →' },
      { href: '/portfolio', text: 'Add funds to your portfolio →' },
      { href: '/glossary', text: 'Learn fund terms →' },
    ],
    breadcrumbName: 'Fund Explorer',
    breadcrumbPosition: 3,
    sitemapPriority: '0.9',
    sitemapChangefreq: 'daily',
    schemaType: 'CollectionPage',
    schemaExtra: {
      "mainContentOfPage": { "@type": "WebPageElement", "description": "Searchable database of 3,700+ Indian mutual funds with detailed metrics" },
      "significantLink": ["https://mutualfundassessor.web.app/top-funds", "https://mutualfundassessor.web.app/portfolio"]
    },
  },
  '/analysis': {
    title: 'Portfolio Analysis — AI Health Check for Your Mutual Funds | MF Assessor',
    description: 'Get a comprehensive AI-powered health check of your mutual fund portfolio. Diversification score, sector analysis, risk-return profile, VaR, stress testing, market regime detection, and goal alignment.',
    ogTitle: 'Portfolio Analysis — AI Health Check for Mutual Funds',
    ogDescription: 'AI health check: diversification score, sector analysis, VaR, stress testing, market regime detection for your portfolio.',
    keywords: 'portfolio analysis, diversification score, sector allocation, risk return profile, VaR, stress test, market regime, portfolio health, correlation matrix India',
    h1: 'Portfolio Analysis — AI-Powered Health Check',
    noscriptBody: 'Get a comprehensive AI-powered health check of your mutual fund portfolio. Includes diversification scoring, sector concentration analysis, risk-return profiling with VaR and CVaR, stress testing against historical crises, market regime detection, fund correlation matrix, overlap detection, and financial goal alignment.',
    noscriptLinks: [
      { href: '/suggestions', text: 'Get recommendations →' },
      { href: '/portfolio', text: 'Manage your portfolio →' },
      { href: '/glossary', text: 'Understand analysis terms →' },
    ],
    breadcrumbName: 'Portfolio Analysis',
    breadcrumbPosition: 4,
    sitemapPriority: '0.9',
    sitemapChangefreq: 'daily',
    schemaType: 'WebPage',
    schemaExtra: {
      "mainContentOfPage": { "@type": "WebPageElement", "description": "AI-powered portfolio analysis with stress testing, VaR, market regime detection, and diversification scoring" },
      "significantLink": ["https://mutualfundassessor.web.app/suggestions", "https://mutualfundassessor.web.app/portfolio"]
    },
  },
  '/suggestions': {
    title: 'AI Portfolio Expert — ML-Powered Fund Suggestions & SIP Optimization | MF Assessor',
    description: 'Get personalized mutual fund recommendations powered by machine learning. Optimal SIP allocation, rebalancing advice, behavioral insights, tax optimization, gap analysis, and top fund picks across 28 categories.',
    ogTitle: 'AI Portfolio Expert — ML-Powered Fund Recommendations',
    ogDescription: 'Personalized fund recommendations, SIP optimization, behavioral insights, tax optimization, and top picks across 28 categories.',
    keywords: 'fund recommendations, SIP optimization, rebalancing, mutual fund suggestions, ML scoring, top funds, portfolio optimization, behavioral finance, tax optimization mutual funds',
    h1: 'AI Portfolio Expert — ML-Powered Fund Suggestions',
    noscriptBody: 'Get personalized mutual fund recommendations powered by machine learning. Includes optimal SIP allocation, rebalancing suggestions, behavioral bias detection, tax optimization insights, redundancy detection, gap analysis, and top fund picks across 28 categories.',
    noscriptLinks: [
      { href: '/analysis', text: 'View detailed analysis →' },
      { href: '/top-funds', text: 'Browse top-ranked funds →' },
      { href: '/portfolio', text: 'Manage your holdings →' },
    ],
    breadcrumbName: 'AI Portfolio Expert',
    breadcrumbPosition: 5,
    sitemapPriority: '0.8',
    sitemapChangefreq: 'daily',
    schemaType: 'WebPage',
    schemaExtra: {
      "mainContentOfPage": { "@type": "WebPageElement", "description": "ML-powered fund recommendations with behavioral insights and tax optimization" },
      "significantLink": ["https://mutualfundassessor.web.app/analysis", "https://mutualfundassessor.web.app/top-funds"]
    },
  },
  '/top-funds': {
    title: 'Top Funds — ML-Ranked Best Mutual Funds Across 28 categories | MF Assessor',
    description: 'Discover the best mutual funds in India ranked by our ML scoring engine across 28 categories — Large Cap, Mid Cap, Small Cap, ELSS, Index, Sectoral, and more. Updated daily.',
    ogTitle: 'Top Funds India — ML-Ranked Best Mutual Funds 2026',
    ogDescription: 'Best mutual funds in India ranked by ML across 28 categories: Large Cap, Mid Cap, Small Cap, ELSS, Index, and more.',
    keywords: 'best mutual funds India 2026, top funds, large cap funds, mid cap funds, small cap funds, ELSS funds, index funds, ML ranked funds, top mutual funds India',
    h1: 'Top Fund Picks — ML-Ranked Best Mutual Funds Across 28 categories',
    noscriptBody: 'Discover the best mutual funds in India ranked by our ML scoring engine. Browse top picks across 28 categories including Large Cap, Mid Cap, Small Cap, Flexi Cap, ELSS, Index/Passive, Sectoral, Hybrid, Debt, and more. Updated daily with fresh NAV data.',
    noscriptLinks: [
      { href: '/explorer', text: 'Search all 3,700+ funds →' },
      { href: '/portfolio', text: 'Add these funds to portfolio →' },
      { href: '/analysis', text: 'Analyze your portfolio →' },
    ],
    breadcrumbName: 'Top Funds',
    breadcrumbPosition: 6,
    sitemapPriority: '0.8',
    sitemapChangefreq: 'weekly',
    schemaType: 'CollectionPage',
    schemaExtra: {
      "mainContentOfPage": { "@type": "WebPageElement", "description": "ML-ranked top mutual funds across 28 categories in India" },
      "significantLink": ["https://mutualfundassessor.web.app/explorer", "https://mutualfundassessor.web.app/portfolio"]
    },
  },
  '/glossary': {
    title: 'Mutual Fund Glossary — Learn 50+ Key Investment Terms | MF Assessor',
    description: 'Learn essential mutual fund and investment terms with interactive charts and examples. Understand NAV, XIRR, CAGR, Sharpe Ratio, SIP, SWP, expense ratio, alpha, beta, and more.',
    ogTitle: 'Mutual Fund Glossary — 50+ Investment Terms Explained',
    ogDescription: 'Learn NAV, XIRR, CAGR, Sharpe Ratio, SIP, expense ratio, and 50+ investment terms with interactive visual examples and charts.',
    keywords: 'mutual fund glossary, investment terms, NAV meaning, XIRR explained, CAGR calculator, Sharpe ratio, SIP explained, financial literacy India, investment glossary',
    h1: 'Mutual Fund Glossary — Learn 50+ Investment Terms',
    noscriptBody: `Learn essential mutual fund and investment terms with interactive visual examples and charts.</p>
        <dl>
          <dt><strong>NAV (Net Asset Value)</strong></dt><dd>The per-unit market value of a mutual fund scheme. Calculated as (Total Assets − Liabilities) ÷ Number of Units outstanding.</dd>
          <dt><strong>XIRR (Extended Internal Rate of Return)</strong></dt><dd>The most accurate way to measure your mutual fund portfolio's actual return, accounting for the exact dates and amounts of all your investments and redemptions.</dd>
          <dt><strong>CAGR (Compound Annual Growth Rate)</strong></dt><dd>The mean annual growth rate of an investment over a specified time period longer than one year, assuming profits are reinvested.</dd>
          <dt><strong>Sharpe Ratio</strong></dt><dd>A measure of risk-adjusted return. Calculated as (Fund Return − Risk Free Rate) ÷ Standard Deviation. Higher Sharpe ratio means better risk-adjusted performance.</dd>
          <dt><strong>SIP (Systematic Investment Plan)</strong></dt><dd>Investing a fixed amount in mutual funds at regular intervals (usually monthly) to benefit from rupee cost averaging and compounding.</dd>
          <dt><strong>Expense Ratio</strong></dt><dd>Annual fee charged by the fund house as a percentage of AUM. It covers fund management, administrative, and operational costs. Lower is better for investors.</dd>
          <dt><strong>AUM (Assets Under Management)</strong></dt><dd>The total market value of all investments managed by a mutual fund scheme. Higher AUM generally means more investor confidence.</dd>
          <dt><strong>Alpha</strong></dt><dd>The excess return of a fund compared to its benchmark index. Positive alpha means the fund manager has added value beyond market returns.</dd>
          <dt><strong>Beta</strong></dt><dd>A measure of a fund's volatility relative to the market. Beta &gt; 1 means more volatile than the market, Beta &lt; 1 means less volatile.</dd>
          <dt><strong>Max Drawdown</strong></dt><dd>The maximum observed loss from a peak to a trough before a new peak. It measures the worst-case scenario risk for an investor.</dd>
          <dt><strong>VaR (Value at Risk)</strong></dt><dd>The maximum expected loss over a given time period at a given confidence level. For example, 95% VaR of 5% means you can expect a maximum loss of 5% on 95% of trading days.</dd>
          <dt><strong>ELSS (Equity Linked Savings Scheme)</strong></dt><dd>Tax-saving mutual funds with a 3-year lock-in period that qualify for Section 80C deduction up to ₹1.5 lakh per year under the Income Tax Act.</dd>
          <dt><strong>Sortino Ratio</strong></dt><dd>Similar to Sharpe Ratio but only considers downside deviation, making it more relevant for investors who care about losses rather than overall volatility.</dd>
          <dt><strong>Standard Deviation</strong></dt><dd>A statistical measure of how much a fund's returns deviate from its average return. Higher standard deviation means higher volatility and risk.</dd>
          <dt><strong>SWP (Systematic Withdrawal Plan)</strong></dt><dd>The opposite of SIP — withdraw a fixed amount at regular intervals from your mutual fund investment. Popular for generating retirement income.</dd>
        </dl>
        <p>And 35+ more terms explained with interactive charts and visual examples`,
    noscriptLinks: [
      { href: '/explorer', text: 'Explore mutual funds →' },
      { href: '/analysis', text: 'See these metrics in action →' },
      { href: '/', text: 'Back to dashboard →' },
    ],
    breadcrumbName: 'Glossary',
    breadcrumbPosition: 7,
    sitemapPriority: '0.7',
    sitemapChangefreq: 'monthly',
    schemaType: 'WebPage',
    schemaExtra: {
      "@type": ["WebPage", "EducationalOccupationalProgram"],
      "learningResourceType": "glossary",
      "educationalLevel": "beginner",
      "mainContentOfPage": { "@type": "WebPageElement", "description": "Interactive financial glossary with 50+ mutual fund and investment terms" },
      "significantLink": ["https://mutualfundassessor.web.app/explorer", "https://mutualfundassessor.web.app/analysis"]
    },
  },
  '/profile': {
    title: 'Your Profile — Financial Goals & Risk Settings | MF Assessor',
    description: 'Set your financial profile, risk tolerance, investment goals, and monthly SIP commitment to get personalized mutual fund recommendations tailored for Indian investors.',
    ogTitle: 'Investment Profile — Personalize Your Recommendations',
    ogDescription: 'Set risk tolerance, financial goals, and monthly SIP commitment for personalized mutual fund recommendations.',
    keywords: 'investment profile, risk tolerance, financial goals, SIP amount, investor profile, mutual fund goals India, risk assessment',
    h1: 'Your Investment Profile',
    noscriptBody: 'Set your financial profile including salary, risk tolerance, investment goals, and monthly SIP commitment. This helps generate personalized mutual fund recommendations and portfolio optimization suggestions.',
    noscriptLinks: [
      { href: '/portfolio', text: 'Manage your portfolio →' },
      { href: '/suggestions', text: 'Get personalized recommendations →' },
      { href: '/glossary', text: 'Learn investment terms →' },
    ],
    breadcrumbName: 'Profile',
    breadcrumbPosition: 8,
    sitemapPriority: '0.5',
    sitemapChangefreq: 'weekly',
    schemaType: 'WebPage',
    schemaExtra: {
      "mainContentOfPage": { "@type": "WebPageElement", "description": "Financial profile setup for personalized mutual fund recommendations" },
      "significantLink": ["https://mutualfundassessor.web.app/suggestions", "https://mutualfundassessor.web.app/portfolio"]
    },
  },
  '/compare': {
    title: 'Compare Mutual Funds — Side-by-Side Comparison Tool | MF Assessor',
    description: 'Compare up to 5 Indian mutual funds side-by-side. Returns, risk metrics, expense ratios, fund manager tenure, NAV history, and AI scoring — all in one view.',
    ogTitle: 'Compare Mutual Funds — Side-by-Side Comparison',
    ogDescription: 'Compare up to 5 mutual funds: returns, risk, expense ratios, NAV history, and AI scores side-by-side.',
    keywords: 'compare mutual funds, fund comparison, side by side comparison, mutual fund comparison tool India, best fund comparison, NAV comparison',
    h1: 'Compare Mutual Funds — Side-by-Side Analysis',
    noscriptBody: 'Compare up to 5 Indian mutual funds side-by-side on returns, risk metrics (Sharpe, Sortino, Max Drawdown), expense ratios, AUM, fund manager tenure, NAV history charts, and AI-powered scoring. The best tool to decide between similar funds before investing.',
    noscriptLinks: [
      { href: '/explorer', text: 'Search funds to compare →' },
      { href: '/top-funds', text: 'View top-ranked funds →' },
      { href: '/glossary', text: 'Learn comparison metrics →' },
    ],
    breadcrumbName: 'Compare Funds',
    breadcrumbPosition: 9,
    sitemapPriority: '0.8',
    sitemapChangefreq: 'weekly',
    schemaType: 'WebPage',
    schemaExtra: {
      "mainContentOfPage": { "@type": "WebPageElement", "description": "Side-by-side mutual fund comparison with returns, risk, costs, and AI scores" },
      "significantLink": ["https://mutualfundassessor.web.app/explorer", "https://mutualfundassessor.web.app/top-funds"]
    },
  },
  '/screener': {
    title: 'Fund Screener — Filter 3,700+ Mutual Funds by Any Criteria | MF Assessor',
    description: 'Screen and filter Indian mutual funds by returns, risk level, expense ratio, AUM, category, fund manager, and more. Advanced filters for serious investors.',
    ogTitle: 'Fund Screener — Filter Mutual Funds by Any Criteria',
    ogDescription: 'Advanced screening tool: filter 3,700+ Indian mutual funds by returns, risk, expense ratio, AUM, category, and more.',
    keywords: 'mutual fund screener, fund filter, screen mutual funds India, filter by returns, low expense ratio funds, best funds screener, fund screening tool',
    h1: 'Fund Screener — Advanced Mutual Fund Filtering',
    noscriptBody: 'Screen and filter over 3,700 Indian mutual funds using advanced criteria: minimum returns, maximum expense ratio, AUM range, risk levels, fund categories, and more. Perfect for finding the right fund for your investment goals.',
    noscriptLinks: [
      { href: '/explorer', text: 'Detailed fund analysis →' },
      { href: '/compare', text: 'Compare selected funds →' },
      { href: '/top-funds', text: 'View top-ranked funds →' },
    ],
    breadcrumbName: 'Fund Screener',
    breadcrumbPosition: 10,
    sitemapPriority: '0.8',
    sitemapChangefreq: 'daily',
    schemaType: 'CollectionPage',
    schemaExtra: {
      "mainContentOfPage": { "@type": "WebPageElement", "description": "Advanced mutual fund screening tool with multi-criteria filtering" },
      "significantLink": ["https://mutualfundassessor.web.app/explorer", "https://mutualfundassessor.web.app/compare"]
    },
  },
  // --- SEO Blog/Landing Pages for Organic Traffic ---
  '/best-elss-funds': {
    title: 'Best ELSS Tax Saving Mutual Funds 2026 — Top Picks & Comparison | MF Assessor',
    description: 'Compare the best ELSS tax saving mutual funds in India for 2026. Save up to ₹46,800 in taxes under Section 80C. Returns, risk analysis, and expert picks.',
    ogTitle: 'Best ELSS Tax Saving Mutual Funds 2026',
    ogDescription: 'Top ELSS funds ranked by returns, risk, and consistency. Save ₹46,800 in taxes under 80C.',
    keywords: 'best ELSS funds 2026, tax saving mutual funds India, ELSS comparison, section 80C mutual funds, top ELSS returns, tax saving investment, ELSS SIP',
    h1: 'Best ELSS Tax Saving Mutual Funds 2026',
    noscriptBody: 'Compare the best ELSS (Equity Linked Savings Scheme) mutual funds in India for 2026. ELSS funds offer tax deduction up to ₹1.5 lakh under Section 80C with the shortest lock-in of just 3 years among tax-saving instruments. Our AI-powered analysis ranks funds by returns, risk-adjusted performance, fund manager quality, and expense ratios.',
    noscriptLinks: [
      { href: '/screener', text: 'Screen all ELSS funds →' },
      { href: '/explorer', text: 'Detailed fund analysis →' },
      { href: '/glossary', text: 'What is ELSS? →' },
    ],
    breadcrumbName: 'Best ELSS Funds 2026',
    breadcrumbPosition: 11,
    sitemapPriority: '0.9',
    sitemapChangefreq: 'weekly',
    schemaType: 'Article',
    schemaExtra: { "mainContentOfPage": { "@type": "WebPageElement", "description": "Ranked list of best ELSS tax saving mutual funds in India for 2026" } },
  },
  '/sip-calculator': {
    title: 'SIP Calculator — Plan Your Monthly Investment Returns | MF Assessor',
    description: 'Free SIP calculator for Indian mutual funds. See how a monthly SIP grows over 10, 20, or 30 years with step-up increases and the power of compounding.',
    ogTitle: 'SIP Calculator — Monthly Investment Planner',
    ogDescription: 'Calculate SIP returns with compounding. See how ₹5,000/month grows over decades. Free tool.',
    keywords: 'SIP calculator India, mutual fund SIP calculator, monthly investment calculator, SIP returns calculator, compounding calculator, SIP growth projector',
    h1: 'SIP Calculator — Plan Your Monthly Investment',
    noscriptBody: 'Use our free SIP (Systematic Investment Plan) calculator to project how your monthly mutual fund investment grows over time. Factor in realistic return ranges and step-up SIP increases, and compare a SIP against a one-time lumpsum to see how compounding builds your corpus year over year.',
    noscriptLinks: [
      { href: '/analysis', text: 'Analyze your portfolio →' },
      { href: '/explorer', text: 'Find funds to invest in →' },
      { href: '/glossary', text: 'What is SIP? →' },
    ],
    breadcrumbName: 'SIP Calculator',
    breadcrumbPosition: 12,
    sitemapPriority: '0.9',
    sitemapChangefreq: 'monthly',
    schemaType: 'WebApplication',
    schemaExtra: { "applicationCategory": "FinanceApplication", "operatingSystem": "Web" },
  },
  '/mutual-fund-basics': {
    title: 'Mutual Fund Basics for Beginners — Complete Guide India 2026 | MF Assessor',
    description: 'Learn mutual fund investing from scratch. NAV, SIP, ELSS, direct vs regular, risk types, and how to start investing with just ₹500/month. Beginner-friendly guide.',
    ogTitle: 'Mutual Fund Basics — Beginner Guide India 2026',
    ogDescription: 'Complete beginner guide to mutual funds in India. Learn NAV, SIP, ELSS, risk types, and start with ₹500/month.',
    keywords: 'mutual fund basics India, beginner guide mutual funds, how to invest in mutual funds, mutual fund for beginners, SIP for beginners, NAV explained, ELSS explained',
    h1: 'Mutual Fund Basics for Beginners — India 2026',
    noscriptBody: 'A comprehensive beginner guide to mutual fund investing in India. Learn what NAV means, how SIP works, difference between direct and regular plans, types of mutual funds (equity, debt, hybrid), risk assessment, and how to start investing with as little as ₹500/month.',
    noscriptLinks: [
      { href: '/glossary', text: 'Financial terms glossary →' },
      { href: '/explorer', text: 'Explore mutual funds →' },
      { href: '/screener', text: 'Screen funds by criteria →' },
    ],
    breadcrumbName: 'MF Basics',
    breadcrumbPosition: 13,
    sitemapPriority: '0.8',
    sitemapChangefreq: 'monthly',
    schemaType: 'Article',
    schemaExtra: { "educationalLevel": "beginner", "learningResourceType": "guide" },
  },
  '/how-we-score': {
    title: 'How We Score Mutual Funds — Our Transparent /10 Rating Methodology | MF Assessor',
    description: 'The exact, open methodology behind every mutual fund score at Mutual Fund Assessor. Six factors, category-aware weights, peer-relative ranking, and verdict bands. Free and fully transparent.',
    ogTitle: 'How We Score Mutual Funds — Transparent /10 Methodology',
    ogDescription: 'Six factors, category-aware weights, peer-relative ranking, and hype guards. The open method behind every fund score. Free.',
    keywords: 'mutual fund scoring methodology, how mutual funds are rated India, fund rating explained, mutual fund score out of 10, peer ranked mutual funds, transparent fund scoring, mutual fund analysis methodology',
    h1: 'How we score mutual funds',
    noscriptBody: 'The transparent methodology behind every mutual fund score at Mutual Fund Assessor. Each fund earns six factor scores from 0 to 10 (returns, risk-adjusted returns, downside protection, cost, concentration, and consistency), and the weighted average becomes the score out of 10. Weights adapt to the fund type, funds are ranked only against their category peers, missing data lowers confidence rather than inventing numbers, and extreme one-year run-ups are capped. You can change every weight yourself in the Scoring Lab. Free, no login, educational.',
    noscriptLinks: [
      { href: '/scoring-lab', text: 'Set your own weights in the Scoring Lab →' },
      { href: '/top-funds', text: 'See the peer-ranked funds →' },
      { href: '/glossary', text: 'Learn the terms →' },
    ],
    breadcrumbName: 'How We Score',
    breadcrumbPosition: 34,
    sitemapPriority: '0.8',
    sitemapChangefreq: 'monthly',
    schemaType: 'Article',
    schemaExtra: { "mainContentOfPage": { "@type": "WebPageElement", "description": "Transparent methodology for scoring and ranking Indian mutual funds on a 0 to 10 scale" } },
  },
  '/privacy': {
    title: 'Privacy Policy — How Mutual Fund Assessor Protects Your Data | DPDP Compliant',
    description: 'How Mutual Fund Assessor collects, uses, and protects your personal data under India\'s Digital Personal Data Protection Act, 2023. Your rights, processors, retention, and grievance contact.',
    ogTitle: 'Privacy Policy — Mutual Fund Assessor',
    ogDescription: 'How we collect, use, and protect your data under India\'s DPDP Act, 2023. Your rights, our processors, and how to reach our Grievance Officer.',
    keywords: 'privacy policy, DPDP Act 2023, data protection India, mutual fund assessor privacy, personal data rights, grievance officer',
    h1: 'Privacy Policy',
    noscriptBody: 'How Mutual Fund Assessor collects, uses, shares, retains, and protects your personal data in line with India\'s Digital Personal Data Protection Act, 2023. Covers the data we collect, why we use it, our processors, retention, security, your rights to access, correct, erase, and withdraw consent, children\'s data, and how to contact the Grievance Officer.',
    noscriptLinks: [
      { href: '/terms', text: 'Terms of Use →' },
      { href: '/profile', text: 'Manage or delete your data →' },
    ],
    breadcrumbName: 'Privacy Policy',
    breadcrumbPosition: 35,
    sitemapPriority: '0.5',
    sitemapChangefreq: 'yearly',
    schemaType: 'WebPage',
    schemaExtra: {},
  },
  '/terms': {
    title: 'Terms of Use — Mutual Fund Assessor',
    description: 'The terms governing your use of Mutual Fund Assessor, a free educational mutual fund research tool for India. Not investment advice. 18+.',
    ogTitle: 'Terms of Use — Mutual Fund Assessor',
    ogDescription: 'The terms for using Mutual Fund Assessor, a free educational fund research tool. Not investment advice.',
    keywords: 'terms of use, mutual fund assessor terms, educational tool disclaimer, not investment advice India',
    h1: 'Terms of Use',
    noscriptBody: 'The terms governing your use of Mutual Fund Assessor, a free educational mutual fund research tool for India. It is not investment advice and we are not a SEBI-registered adviser. Covers eligibility (18+), your responsibilities, data accuracy limits, how your personal data is handled under the DPDP Act, limitation of liability, and governing law.',
    noscriptLinks: [
      { href: '/privacy', text: 'Privacy Policy →' },
      { href: '/how-we-score', text: 'How we score funds →' },
    ],
    breadcrumbName: 'Terms of Use',
    breadcrumbPosition: 36,
    sitemapPriority: '0.5',
    sitemapChangefreq: 'yearly',
    schemaType: 'WebPage',
    schemaExtra: {},
  },
}

// --- Route-specific extra JSON-LD schemas ---
const EXTRA_SCHEMAS = {
  '/how-we-score': {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    "mainEntity": [
      { "@type": "Question", "name": "What does a score out of 10 actually mean?", "acceptedAnswer": { "@type": "Answer", "text": "It is the weighted average of six factor scores, each rated from 0 to 10, rolled into one number. A 7 or above means the fund sits near the top of its category once returns, risk, downside, cost, concentration, and consistency are all considered together." } },
      { "@type": "Question", "name": "Do you rank every fund against every other fund?", "acceptedAnswer": { "@type": "Answer", "text": "No. A fund is scored only against its own category peers, so a small-cap fund is judged against other small-cap funds, never against a liquid fund. That keeps the comparison fair." } },
      { "@type": "Question", "name": "Why is the fund with the highest 1-year return not always on top?", "acceptedAnswer": { "@type": "Answer", "text": "Because a single strong year is the weakest predictor of the future. The 5-year record carries the most weight, and an extreme recent run-up is flagged and capped so short-lived spikes cannot buy a fund a top rating." } },
      { "@type": "Question", "name": "Can I change the weights myself?", "acceptedAnswer": { "@type": "Answer", "text": "Yes. The Scoring Lab lets you move every weight and instantly re-rank funds to match what you care about, whether that is low cost, downside protection, or raw returns. The default weights are shown openly on the methodology page." } },
      { "@type": "Question", "name": "What happens when data is missing?", "acceptedAnswer": { "@type": "Answer", "text": "A fund is never given a fake number. Missing inputs lower the confidence attached to its score, and that reduced confidence is shown alongside the rating so you know how complete the picture is." } },
      { "@type": "Question", "name": "Is this investment advice?", "acceptedAnswer": { "@type": "Answer", "text": "No. It is a free, educational research aid that shows how funds compare on objective, published factors. It is designed to inform your own decision, not to replace a professional advisor." } }
    ]
  },
  '/glossary': {
    "@context": "https://schema.org",
    "@type": "DefinedTermSet",
    "name": "Mutual Fund Investment Glossary",
    "description": "Comprehensive glossary of 50+ mutual fund and investment terms for Indian investors",
    "url": `${BASE_URL}/glossary`,
    "inLanguage": "en-IN",
    "hasDefinedTerm": [
      { "@type": "DefinedTerm", "name": "NAV", "description": "Net Asset Value — the per-unit market value of a mutual fund scheme, calculated as (Total Assets − Liabilities) ÷ Number of Units" },
      { "@type": "DefinedTerm", "name": "XIRR", "description": "Extended Internal Rate of Return — the most accurate return metric for SIP investments, accounting for exact dates and amounts of all cash flows" },
      { "@type": "DefinedTerm", "name": "CAGR", "description": "Compound Annual Growth Rate — the mean annual growth rate of an investment over a specified time period longer than one year" },
      { "@type": "DefinedTerm", "name": "Sharpe Ratio", "description": "A measure of risk-adjusted return, calculated as (Fund Return − Risk Free Rate) ÷ Standard Deviation. Higher is better." },
      { "@type": "DefinedTerm", "name": "Sortino Ratio", "description": "Similar to Sharpe but only penalizes downside volatility, making it more relevant for investors who care about losses, not overall variance" },
      { "@type": "DefinedTerm", "name": "SIP", "description": "Systematic Investment Plan — investing a fixed amount in mutual funds at regular intervals (usually monthly) to benefit from rupee cost averaging" },
      { "@type": "DefinedTerm", "name": "Expense Ratio", "description": "Annual fee charged by the fund house as a percentage of AUM, deducted from NAV daily. Lower expense ratios mean more returns for investors." },
      { "@type": "DefinedTerm", "name": "AUM", "description": "Assets Under Management — the total market value of all investments managed by a mutual fund scheme" },
      { "@type": "DefinedTerm", "name": "Alpha", "description": "The excess return of a fund compared to its benchmark index. Positive alpha means the fund outperformed its benchmark." },
      { "@type": "DefinedTerm", "name": "Beta", "description": "A measure of a fund's volatility relative to the market. Beta > 1 means more volatile than the market, Beta < 1 means less volatile." },
      { "@type": "DefinedTerm", "name": "Standard Deviation", "description": "A measure of how much a fund's returns deviate from its average return. Higher standard deviation means higher volatility and risk." },
      { "@type": "DefinedTerm", "name": "Max Drawdown", "description": "The maximum observed loss from a peak to a trough of a fund, before a new peak is attained. Measures worst-case scenario risk." },
      { "@type": "DefinedTerm", "name": "VaR", "description": "Value at Risk — the maximum expected loss over a given time period at a given confidence level (e.g., 95% VaR of 5% means max 5% loss expected on 95% of days)" },
      { "@type": "DefinedTerm", "name": "ELSS", "description": "Equity Linked Savings Scheme — tax-saving mutual funds with a 3-year lock-in that qualify for Section 80C deduction up to ₹1.5 lakh per year" },
      { "@type": "DefinedTerm", "name": "SWP", "description": "Systematic Withdrawal Plan — the opposite of SIP, where you withdraw a fixed amount at regular intervals from your mutual fund investment" }
    ]
  },
  '/explorer': {
    "@context": "https://schema.org",
    "@type": "DataCatalog",
    "name": "Indian Mutual Fund Database",
    "description": "Search and compare 3,700+ Indian mutual funds with NAV history, returns, risk metrics, expense ratios, and AI-powered scoring",
    "url": `${BASE_URL}/explorer`,
    "creator": { "@type": "Organization", "name": "Mutual Fund Assessor" },
    "dataset": {
      "@type": "Dataset",
      "name": "AMFI Mutual Fund Data",
      "description": "Comprehensive dataset of 3,700+ mutual fund schemes listed on AMFI India with daily NAV, historical returns, expense ratios, AUM, and category classification",
      "keywords": ["mutual funds", "NAV", "India", "AMFI", "returns", "expense ratio"],
      "license": "https://www.amfiindia.com/",
      "temporalCoverage": "2015/2026",
      "spatialCoverage": { "@type": "Place", "name": "India" }
    }
  },
  '/top-funds': {
    "@context": "https://schema.org",
    "@type": "ItemList",
    "name": "Top Mutual Funds India — ML-Ranked Across 28 categories",
    "description": "Best performing mutual funds in India ranked by ML scoring across Large Cap, Mid Cap, Small Cap, ELSS, Index, and 17 more categories",
    "url": `${BASE_URL}/top-funds`,
    "numberOfItems": 22,
    "itemListOrder": "https://schema.org/ItemListOrderDescending",
    "itemListElement": [
      { "@type": "ListItem", "position": 1, "name": "Best Large Cap Mutual Funds India", "url": `${BASE_URL}/top-funds` },
      { "@type": "ListItem", "position": 2, "name": "Best Mid Cap Mutual Funds India", "url": `${BASE_URL}/top-funds` },
      { "@type": "ListItem", "position": 3, "name": "Best Small Cap Mutual Funds India", "url": `${BASE_URL}/top-funds` },
      { "@type": "ListItem", "position": 4, "name": "Best Flexi Cap Mutual Funds India", "url": `${BASE_URL}/top-funds` },
      { "@type": "ListItem", "position": 5, "name": "Best ELSS Tax Saver Funds India", "url": `${BASE_URL}/top-funds` },
      { "@type": "ListItem", "position": 6, "name": "Best Index Funds India", "url": `${BASE_URL}/top-funds` },
      { "@type": "ListItem", "position": 7, "name": "Best Sectoral Funds India", "url": `${BASE_URL}/top-funds` },
      { "@type": "ListItem", "position": 8, "name": "Best Hybrid Balanced Funds India", "url": `${BASE_URL}/top-funds` },
      { "@type": "ListItem", "position": 9, "name": "Best Debt Funds India", "url": `${BASE_URL}/top-funds` },
      { "@type": "ListItem", "position": 10, "name": "Best Value / Contra Funds India", "url": `${BASE_URL}/top-funds` }
    ]
  },
  '/analysis': {
    "@context": "https://schema.org",
    "@type": "AnalysisNewsArticle",
    "headline": "AI-Powered Portfolio Health Check",
    "description": "Comprehensive analysis of your mutual fund portfolio including diversification, risk metrics, stress testing, and market regime detection",
    "url": `${BASE_URL}/analysis`,
    "author": { "@type": "Organization", "name": "Mutual Fund Assessor" },
    "publisher": { "@type": "Organization", "name": "Mutual Fund Assessor", "logo": { "@type": "ImageObject", "url": `${BASE_URL}/lotus.svg` } },
    "dateModified": TODAY,
    "inLanguage": "en-IN",
    "about": [
      { "@type": "Thing", "name": "Portfolio Diversification" },
      { "@type": "Thing", "name": "Value at Risk" },
      { "@type": "Thing", "name": "Stress Testing" },
      { "@type": "Thing", "name": "Market Regime Detection" }
    ]
  },
  '/compare': {
    "@context": "https://schema.org",
    "@type": "WebApplication",
    "name": "Mutual Fund Comparison Tool",
    "description": "Compare up to 5 Indian mutual funds side-by-side on returns, risk, expense ratios, and AI-powered scoring",
    "url": `${BASE_URL}/compare`,
    "applicationCategory": "FinanceApplication",
    "featureList": [
      "Side-by-side returns comparison (1Y, 3Y, 5Y)",
      "Risk metrics comparison (Sharpe, Sortino, Max Drawdown)",
      "Expense ratio and AUM comparison",
      "NAV history overlay chart",
      "AI-powered fund scoring"
    ]
  },
  '/screener': {
    "@context": "https://schema.org",
    "@type": "WebApplication",
    "name": "Mutual Fund Screener India",
    "description": "Advanced screening tool to filter 3,700+ Indian mutual funds by returns, risk level, expense ratio, AUM, and category",
    "url": `${BASE_URL}/screener`,
    "applicationCategory": "FinanceApplication",
    "featureList": [
      "Filter by minimum returns",
      "Filter by maximum expense ratio",
      "Filter by fund category",
      "Filter by AUM range",
      "Filter by risk level",
      "Sort by any metric"
    ]
  }
}

// --- Programmatic per-category landing pages (single source of truth: src/data/categoryPages.js) ---
// Merge a PAGES entry + a FAQPage schema for every curated category. The visible page
// (BestCategoryFunds.jsx) fetches the live ranked list at runtime, so the prerendered HTML
// intentionally carries only the stable copy and FAQ structured data, never baked fund names.
CATEGORY_PAGES.forEach((cfg, i) => {
  const route = `/best-${cfg.slug}-funds`
  const nameLc = cfg.name.toLowerCase()
  const relatedLinks = (cfg.related || [])
    .map(rel => CATEGORY_PAGES.find(c => c.slug === rel))
    .filter(Boolean)
    .slice(0, 2)
    .map(rc => ({ href: `/best-${rc.slug}-funds`, text: `Best ${rc.name} funds →` }))

  PAGES[route] = {
    title: cfg.metaTitle,
    description: cfg.metaDescription,
    ogTitle: `Best ${cfg.name} Mutual Funds 2026`,
    ogDescription: cfg.metaDescription,
    keywords: cfg.keywords,
    h1: `Best ${cfg.name} Mutual Funds 2026`,
    noscriptBody: `${cfg.intro} ${cfg.whatIs}`,
    noscriptLinks: [
      { href: '/top-funds', text: 'Browse peer-ranked funds across every category →' },
      { href: '/screener', text: `Screen every ${nameLc} fund →` },
      ...relatedLinks,
    ],
    breadcrumbName: `Best ${cfg.name} Funds`,
    breadcrumbPosition: 14 + i,
    sitemapPriority: '0.8',
    sitemapChangefreq: 'weekly',
    schemaType: 'Article',
    schemaExtra: {
      "mainContentOfPage": {
        "@type": "WebPageElement",
        "description": `Peer-ranked list of the best ${nameLc} mutual funds in India for 2026, scored against their own category`,
      },
    },
  }

  EXTRA_SCHEMAS[route] = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    "mainEntity": cfg.faqs.map(f => ({
      "@type": "Question",
      "name": f.q,
      "acceptedAnswer": { "@type": "Answer", "text": f.a },
    })),
  }
})

// --- Build per-route BreadcrumbList JSON-LD ---
function buildBreadcrumbLD(route, meta) {
  return JSON.stringify({
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    "itemListElement": [
      { "@type": "ListItem", "position": 1, "name": "Home", "item": `${BASE_URL}/` },
      { "@type": "ListItem", "position": 2, "name": meta.breadcrumbName, "item": `${BASE_URL}${route}` }
    ]
  }, null, 6)
}

// --- Build per-route WebPage JSON-LD ---
function buildWebPageLD(route, meta) {
  const schema = {
    "@context": "https://schema.org",
    "@type": meta.schemaType || "WebPage",
    "name": meta.h1,
    "url": `${BASE_URL}${route}`,
    "description": meta.description,
    "inLanguage": "en-IN",
    "dateModified": TODAY,
    "isPartOf": {
      "@type": "WebSite",
      "name": "Mutual Fund Assessor",
      "url": BASE_URL
    },
    "breadcrumb": {
      "@type": "BreadcrumbList",
      "itemListElement": [
        { "@type": "ListItem", "position": 1, "name": "Home", "item": `${BASE_URL}/` },
        { "@type": "ListItem", "position": 2, "name": meta.breadcrumbName, "item": `${BASE_URL}${route}` }
      ]
    },
    "speakable": {
      "@type": "SpeakableSpecification",
      "cssSelector": ["h1", ".section-title"]
    }
  }
  if (meta.schemaExtra) {
    Object.assign(schema, meta.schemaExtra)
  }
  return JSON.stringify(schema, null, 6)
}

// --- Generate per-route HTML files ---
const baseHtml = readFileSync(join(DIST, 'index.html'), 'utf-8')
let generated = 0

for (const [route, meta] of Object.entries(PAGES)) {
  let html = baseHtml

  // Replace <title>
  html = html.replace(/<title>[^<]*<\/title>/, `<title>${meta.title}</title>`)

  // Replace meta description
  html = html.replace(
    /<meta name="description" content="[^"]*"/,
    `<meta name="description" content="${meta.description}"`
  )

  // Replace meta keywords
  html = html.replace(
    /<meta name="keywords" content="[^"]*"/,
    `<meta name="keywords" content="${meta.keywords}"`
  )

  // Replace canonical URL
  html = html.replace(
    /<link rel="canonical" href="[^"]*"/,
    `<link rel="canonical" href="${BASE_URL}${route}"`
  )

  // Replace hreflang URLs (update all three: en-IN, en, x-default)
  html = html.replace(
    /hreflang="en-IN" href="[^"]*"/,
    `hreflang="en-IN" href="${BASE_URL}${route}"`
  )
  html = html.replace(
    /hreflang="en" href="[^"]*"/,
    `hreflang="en" href="${BASE_URL}${route}"`
  )
  html = html.replace(
    /hreflang="x-default" href="[^"]*"/,
    `hreflang="x-default" href="${BASE_URL}${route}"`
  )

  // Replace OG tags
  html = html.replace(/<meta property="og:url" content="[^"]*"/, `<meta property="og:url" content="${BASE_URL}${route}"`)
  html = html.replace(/<meta property="og:title" content="[^"]*"/, `<meta property="og:title" content="${meta.ogTitle}"`)
  html = html.replace(/<meta property="og:description" content="[^"]*"/, `<meta property="og:description" content="${meta.ogDescription}"`)

  // Replace Twitter tags
  html = html.replace(/<meta name="twitter:title" content="[^"]*"/, `<meta name="twitter:title" content="${meta.ogTitle}"`)
  html = html.replace(/<meta name="twitter:description" content="[^"]*"/, `<meta name="twitter:description" content="${meta.ogDescription}"`)

  // Inject per-route BreadcrumbList + WebPage + route-specific JSON-LD before closing </head>
  const breadcrumbLD = `\n    <!-- Per-route Breadcrumb -->\n    <script type="application/ld+json">\n    ${buildBreadcrumbLD(route, meta)}\n    </script>`
  const webPageLD = `\n    <!-- Per-route WebPage -->\n    <script type="application/ld+json">\n    ${buildWebPageLD(route, meta)}\n    </script>`
  const extraSchema = EXTRA_SCHEMAS[route]
    ? `\n    <!-- Per-route Rich Schema -->\n    <script type="application/ld+json">\n    ${JSON.stringify(EXTRA_SCHEMAS[route], null, 6)}\n    </script>`
    : ''
  html = html.replace('</head>', `${breadcrumbLD}${webPageLD}${extraSchema}\n  </head>`)

  // Build noscript internal links
  const noscriptLinks = (meta.noscriptLinks || []).map(l =>
    `<li><a href="${l.href}">${l.text}</a></li>`
  ).join('\n            ')

  // Replace noscript content with page-specific content + internal links
  html = html.replace(
    /<noscript>[\s\S]*?<\/noscript>/,
    `<noscript>
      <div style="padding:2rem;max-width:800px;margin:0 auto;font-family:system-ui,sans-serif;line-height:1.6">
        <h1>${meta.h1}</h1>
        <p>${meta.noscriptBody}</p>
        <p>Please enable JavaScript to use this application.</p>
        <nav>
          <h2>Related Pages</h2>
          <ul>
            ${noscriptLinks}
            <li><a href="${BASE_URL}">← Back to Mutual Fund Assessor</a></li>
          </ul>
        </nav>
      </div>
    </noscript>`
  )

  // Write to dist/[route]/index.html
  const dir = join(DIST, route.slice(1))
  if (!existsSync(dir)) mkdirSync(dir, { recursive: true })
  writeFileSync(join(dir, 'index.html'), html)
  generated++
  console.log(`  ✓ ${route}/index.html`)
}

// --- Auto-generate sitemap.xml with current build date ---
const sitemapEntries = [
  { loc: '/', priority: '1.0', changefreq: 'daily' },
  ...Object.entries(PAGES).map(([route, meta]) => ({
    loc: route,
    priority: meta.sitemapPriority,
    changefreq: meta.sitemapChangefreq,
  })),
]

const sitemapXml = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:xhtml="http://www.w3.org/1999/xhtml"
        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">
${sitemapEntries.map(entry => `  <url>
    <loc>${BASE_URL}${entry.loc}</loc>
    <lastmod>${TODAY}</lastmod>
    <changefreq>${entry.changefreq}</changefreq>
    <priority>${entry.priority}</priority>
    <xhtml:link rel="alternate" hreflang="en-IN" href="${BASE_URL}${entry.loc}" />
    <xhtml:link rel="alternate" hreflang="en" href="${BASE_URL}${entry.loc}" />
    <xhtml:link rel="alternate" hreflang="x-default" href="${BASE_URL}${entry.loc}" />
    <image:image>
      <image:loc>${BASE_URL}/og-image.png</image:loc>
      <image:title>Mutual Fund Assessor — AI-Powered Portfolio Analysis</image:title>
    </image:image>
  </url>`).join('\n')}
</urlset>
`

writeFileSync(join(DIST, 'sitemap.xml'), sitemapXml)
console.log(`  ✓ sitemap.xml (${sitemapEntries.length} URLs, lastmod: ${TODAY})`)

// --- Ping search engines about sitemap update ---
const PING_URLS = [
  `https://www.google.com/ping?sitemap=${encodeURIComponent(`${BASE_URL}/sitemap.xml`)}`,
  `https://www.bing.com/ping?sitemap=${encodeURIComponent(`${BASE_URL}/sitemap.xml`)}`,
]

async function pingSearchEngines() {
  for (const url of PING_URLS) {
    try {
      const resp = await fetch(url)
      console.log(`  ✓ Pinged ${new URL(url).hostname} — ${resp.status}`)
    } catch (e) {
      console.log(`  ✗ Ping failed for ${new URL(url).hostname}: ${e.message}`)
    }
  }
}

pingSearchEngines().catch(() => {})

console.log(`\n✅ Generated ${generated} SEO pages + sitemap.xml`)
