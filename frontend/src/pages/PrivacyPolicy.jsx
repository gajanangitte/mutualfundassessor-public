import { Link } from 'react-router-dom'
import SEO from '../components/SEO'
import { openConsentSettings } from '../lib/consent'
import { CONTACT_EMAIL as GRIEVANCE_EMAIL } from '../lib/publicConfig'

const LAST_UPDATED = '5 April 2026'

function Section({ id, title, children }) {
  return (
    <section id={id} className="space-y-3">
      <h2 className="text-lg sm:text-xl font-bold" style={{ color: 'var(--text-primary)' }}>{title}</h2>
      <div className="space-y-2 text-sm sm:text-base leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
        {children}
      </div>
    </section>
  )
}

export default function PrivacyPolicy() {
  return (
    <div className="max-w-3xl mx-auto space-y-8 pb-6">
      <SEO
        path="/privacy"
        meta={{
          title: 'Privacy Policy — How Mutual Fund Assessor Protects Your Data | DPDP Compliant',
          description: 'How Mutual Fund Assessor collects, uses, and protects your personal data under India\'s Digital Personal Data Protection Act, 2023. Your rights, our processors, retention, and grievance contact.',
          keywords: 'privacy policy, DPDP Act 2023, data protection India, mutual fund assessor privacy, personal data rights, grievance officer',
          type: 'website',
        }}
      />

      <header className="space-y-3">
        <nav className="text-xs" style={{ color: 'var(--text-tertiary)' }} aria-label="Breadcrumb">
          <Link to="/" className="hover:underline">Home</Link>
          <span className="mx-1.5">/</span>
          <span style={{ color: 'var(--text-secondary)' }}>Privacy Policy</span>
        </nav>
        <h1 className="text-2xl sm:text-3xl font-black" style={{ color: 'var(--text-primary)' }}>
          Privacy Policy
        </h1>
        <p className="text-sm" style={{ color: 'var(--text-tertiary)' }}>Last updated: {LAST_UPDATED}</p>
        <p className="text-sm sm:text-base leading-relaxed" style={{ color: 'var(--text-secondary)' }}>
          This policy explains what personal data Mutual Fund Assessor (an ANMYA product, &ldquo;we&rdquo;, &ldquo;us&rdquo;)
          collects, why we collect it, who we share it with, and the rights you have over it. We process personal
          data in line with India&rsquo;s Digital Personal Data Protection Act, 2023 (the &ldquo;DPDP Act&rdquo;). By
          using the app you are the Data Principal and we are the Data Fiduciary.
        </p>
      </header>

      <Section id="data-we-collect" title="1. What we collect">
        <p>We only collect what the app needs to work, and most of it is data you choose to enter:</p>
        <ul className="list-disc space-y-1.5 pl-5">
          <li><strong>Account &amp; identity</strong> — when you sign in with Google, email/password, or a magic link via Firebase Authentication: your email address, display name, profile photo URL, and a Firebase user ID.</li>
          <li><strong>Guest identifier</strong> — before you sign in, a signed anonymous ID is stored in your browser so your work can be saved. It is not linked to your real identity.</li>
          <li><strong>Financial profile</strong> — figures you enter such as monthly income, monthly investment commitment, risk tolerance, tax regime, and financial goals.</li>
          <li><strong>Portfolio data</strong> — mutual fund holdings, units, invested amounts, SIP details, transactions, and watchlist entries that you add or import.</li>
          <li><strong>Usage analytics (consent only)</strong> — if, and only if, you accept analytics cookies: pages visited, features used, device/browser type, and approximate location inferred from your IP, via Google Analytics 4.</li>
          <li><strong>Technical &amp; security data</strong> — server request logs and IP address, used to operate and secure the service.</li>
        </ul>
        <p>We do <strong>not</strong> collect your PAN, Aadhaar, bank account, or demat credentials, and we never ask for your broker or CAS passwords to be stored — statement files you upload are parsed and not retained as raw files.</p>
      </Section>

      <Section id="why" title="2. Why we use it (purposes)">
        <ul className="list-disc space-y-1.5 pl-5">
          <li>To provide fund scoring, portfolio tracking, health checks, and educational recommendations.</li>
          <li>To save your data and sync it across your devices when you sign in.</li>
          <li>To send only the email reminders you explicitly opt into (weekly digest, watchlist alerts).</li>
          <li>To understand usage and improve the product — using consented analytics only.</li>
          <li>To keep the service secure, prevent abuse, debug issues, and meet legal obligations.</li>
        </ul>
        <p><strong>Legal basis:</strong> we rely on your consent under the DPDP Act. You can withdraw consent at any time (see your rights below), and withdrawing is as easy as giving it.</p>
      </Section>

      <Section id="sharing" title="3. Who we share it with">
        <p>We do <strong>not</strong> sell your personal data. We use a small set of reputable processors purely to run the service:</p>
        <ul className="list-disc space-y-1.5 pl-5">
          <li><strong>Google Firebase Authentication &amp; Hosting</strong> — sign-in and app delivery.</li>
          <li><strong>Google Analytics 4</strong> — usage analytics, loaded only after you accept.</li>
          <li><strong>Microsoft Azure</strong> — backend application hosting and database.</li>
          <li><strong>Cashfree Payments</strong> — only if you voluntarily choose to support/donate; they process the payment, we do not store your card details.</li>
          <li><strong>Resend</strong> — delivers the reminder emails you opt into.</li>
        </ul>
        <p>We fetch public mutual fund data from sources such as AMFI; we never send them your personal data. Some processors may store data on servers outside India, using standard contractual and security safeguards.</p>
      </Section>

      <Section id="retention" title="4. How long we keep it">
        <p>We keep your account and portfolio data while your account is active so the service is useful to you. When you delete your account, we erase your personal data promptly (payment records may be retained only as required by law, without your profile linkage). Guest data lives with your browser identifier and is removed when you clear it or ask us to erase it. We retain data only as long as the purpose requires or the law demands.</p>
      </Section>

      <Section id="security" title="5. How we protect it">
        <p>We use HTTPS in transit, signed tokens for guest and authenticated access, server-side access controls, and least-privilege processor access. No online service can promise perfect security, but we apply reasonable safeguards and review them.</p>
      </Section>

      <Section id="rights" title="6. Your rights (DPDP Act)">
        <p>As a Data Principal you can:</p>
        <ul className="list-disc space-y-1.5 pl-5">
          <li><strong>Access &amp; download your data</strong> — export everything we hold about you from <Link to="/profile" className="text-indigo-500 hover:underline">your Profile → &ldquo;Download my data&rdquo;</Link>.</li>
          <li><strong>Correct or update</strong> — edit your profile, goals, and holdings any time in the app.</li>
          <li><strong>Erase</strong> — delete your account and associated personal data from <Link to="/profile" className="text-indigo-500 hover:underline">your Profile → &ldquo;Delete my account&rdquo;</Link>, or by emailing us.</li>
          <li><strong>Withdraw consent</strong> — decline or turn off analytics any time via{' '}
            <button type="button" onClick={openConsentSettings} className="text-indigo-500 hover:underline">cookie preferences</button>.</li>
          <li><strong>Grievance redressal</strong> — raise any concern with our Grievance Officer (below).</li>
          <li><strong>Nominate</strong> — you may nominate another individual to exercise your rights in the event of death or incapacity; contact us to record a nomination.</li>
        </ul>
        <p>We act on verified rights requests within the timelines required by law.</p>
      </Section>

      <Section id="children" title="7. Children">
        <p>The service is intended for users aged 18 and above and is not directed at children. We do not knowingly collect the personal data of anyone under 18. If you believe a minor has provided us data, contact us and we will delete it.</p>
      </Section>

      <Section id="grievance" title="8. Grievance Officer &amp; complaints">
        <p>For any privacy question, request, or complaint, contact our Grievance Officer:</p>
        <div className="rounded-xl border p-4" style={{ backgroundColor: 'rgba(99,102,241,0.06)', borderColor: 'rgba(99,102,241,0.25)' }}>
          <p><strong>Grievance Officer</strong>, ANMYA — Mutual Fund Assessor</p>
          <p>Email: <a href={`mailto:${GRIEVANCE_EMAIL}`} className="text-indigo-500 hover:underline">{GRIEVANCE_EMAIL}</a></p>
        </div>
        <p>If you are not satisfied with our response, you have the right to complain to the Data Protection Board of India under the DPDP Act.</p>
      </Section>

      <Section id="changes" title="9. Changes to this policy">
        <p>We may update this policy as the app or the law evolves. We will revise the &ldquo;last updated&rdquo; date above and, for material changes, ask for your consent again where required.</p>
      </Section>

      <Section id="contact" title="10. Contact">
        <p>Questions? Email us at <a href={`mailto:${GRIEVANCE_EMAIL}`} className="text-indigo-500 hover:underline">{GRIEVANCE_EMAIL}</a>. See also our <Link to="/terms" className="text-indigo-500 hover:underline">Terms of Use</Link>.</p>
      </Section>

      <p className="text-xs leading-relaxed" style={{ color: 'var(--text-tertiary)' }}>
        Mutual Fund Assessor is a free, educational research tool. It is not investment advice and we are not a
        SEBI-registered investment adviser. Mutual fund investments are subject to market risks; read all
        scheme-related documents carefully.
      </p>
    </div>
  )
}
