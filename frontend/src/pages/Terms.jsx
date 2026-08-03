import { Link } from 'react-router-dom'
import SEO from '../components/SEO'
import { CONTACT_EMAIL } from '../lib/publicConfig'

const LAST_UPDATED = '5 April 2026'

function Section({ title, children }) {
  return (
    <section className="space-y-3">
      <h2 className="text-lg sm:text-xl font-bold" style={{ color: 'var(--text-primary)' }}>{title}</h2>
      <div className="space-y-2 text-sm sm:text-base leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
        {children}
      </div>
    </section>
  )
}

export default function Terms() {
  return (
    <div className="max-w-3xl mx-auto space-y-8 pb-6">
      <SEO
        path="/terms"
        meta={{
          title: 'Terms of Use — Mutual Fund Assessor',
          description: 'The terms governing your use of Mutual Fund Assessor, a free educational mutual fund research tool for India. Not investment advice. 18+.',
          keywords: 'terms of use, mutual fund assessor terms, educational tool disclaimer, not investment advice India',
          type: 'website',
        }}
      />

      <header className="space-y-3">
        <nav className="text-xs" style={{ color: 'var(--text-tertiary)' }} aria-label="Breadcrumb">
          <Link to="/" className="hover:underline">Home</Link>
          <span className="mx-1.5">/</span>
          <span style={{ color: 'var(--text-secondary)' }}>Terms of Use</span>
        </nav>
        <h1 className="text-2xl sm:text-3xl font-black" style={{ color: 'var(--text-primary)' }}>
          Terms of Use
        </h1>
        <p className="text-sm" style={{ color: 'var(--text-tertiary)' }}>Last updated: {LAST_UPDATED}</p>
        <p className="text-sm sm:text-base leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          By using Mutual Fund Assessor (an ANMYA product) you agree to these terms. Please read them together with
          our <Link to="/privacy" className="text-indigo-500 hover:underline">Privacy Policy</Link>.
        </p>
      </header>

      <Section title="1. What this service is">
        <p>Mutual Fund Assessor is a free, educational research tool that scores and compares Indian mutual funds using published, objective factors, and helps you track a portfolio. It is designed to improve financial literacy and help you make your own decisions.</p>
      </Section>

      <Section title="2. Not investment advice">
        <p>We are <strong>not</strong> a SEBI-registered investment adviser, research analyst, or distributor, and nothing on this site is personalised investment, tax, or legal advice. Scores, rankings, projections, and suggestions are informational only. Mutual fund investments are subject to market risks; past performance does not guarantee future returns. Read all scheme-related documents carefully and consult a qualified adviser before investing.</p>
      </Section>

      <Section title="3. Eligibility">
        <p>You must be at least 18 years old and capable of entering into a binding agreement to use this service.</p>
      </Section>

      <Section title="4. Your responsibilities">
        <ul className="list-disc space-y-1.5 pl-5">
          <li>Provide accurate information and keep your account secure.</li>
          <li>Use the service lawfully and not attempt to disrupt, scrape at scale, reverse-engineer, or misuse it.</li>
          <li>Verify any figure that matters to you against the fund&rsquo;s official documents before acting on it.</li>
        </ul>
      </Section>

      <Section title="5. Data accuracy">
        <p>Fund data is sourced from third parties such as AMFI and may contain delays, gaps, or errors. We work to keep NAVs and metrics fresh but do not warrant that all data is complete, accurate, or current at all times.</p>
      </Section>

      <Section title="6. Your data">
        <p>Your personal data is handled as described in our <Link to="/privacy" className="text-indigo-500 hover:underline">Privacy Policy</Link>, in line with the DPDP Act, 2023. You can export or delete your data from your Profile at any time.</p>
      </Section>

      <Section title="7. Limitation of liability">
        <p>The service is provided &ldquo;as is&rdquo; without warranties of any kind. To the maximum extent permitted by law, we are not liable for any investment losses or other damages arising from your use of, or reliance on, the service.</p>
      </Section>

      <Section title="8. Changes">
        <p>We may update these terms and the service over time. Continued use after changes means you accept the updated terms. We will revise the &ldquo;last updated&rdquo; date above.</p>
      </Section>

      <Section title="9. Governing law &amp; contact">
        <p>These terms are governed by the laws of India. Questions? Email <a href={`mailto:${CONTACT_EMAIL}`} className="text-indigo-500 hover:underline">{CONTACT_EMAIL}</a>.</p>
      </Section>
    </div>
  )
}
