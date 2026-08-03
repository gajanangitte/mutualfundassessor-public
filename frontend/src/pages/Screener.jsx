import { useState } from "react";
import { useNavigate } from "react-router-dom";
import SEO from '../components/SEO'
import SEBIDisclaimer from '../components/SEBIDisclaimer'
import { useToast } from '../lib/ToastContext'
import { SkeletonTable } from '../components/Skeleton'
import MarketDisclaimer from '../components/MarketDisclaimer'
import { trackScreenerFilter, bumpSessionEngagement } from '../lib/analytics'
import JargonTip from '../components/JargonTip'
import { authenticatedFetch } from '../lib/api'

const API = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/api\/?$/, "");

const CATEGORIES = [
  "Large Cap", "Mid Cap", "Small Cap", "Flexi Cap", "Multi Cap",
  "Large & Mid Cap", "ELSS", "Index", "Value/Contra", "Focused",
  "Sectoral/Thematic", "Balanced Advantage", "Aggressive Hybrid",
  "Conservative Hybrid", "Multi Asset Allocation", "Equity Savings",
  "Liquid", "Short Duration", "Corporate Bond", "Gilt", "Dynamic Bond",
  "Banking & PSU", "Credit Risk", "Overnight", "Money Market",
  "Gold", "Silver", "International/Global",
];

export default function Screener() {
  const navigate = useNavigate();
  const { error: showError } = useToast();
  const [filters, setFilters] = useState({ category: "", min_return_1y: "", max_expense_ratio: "", min_aum: "", sort_by: "return_1y" });
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(0);
  const LIMIT = 30;

  const search = async (offset = 0) => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (filters.category) params.set("category", filters.category);
      if (filters.min_return_1y) params.set("min_return_1y", filters.min_return_1y);
      if (filters.max_expense_ratio) params.set("max_expense_ratio", filters.max_expense_ratio);
      if (filters.min_aum) params.set("min_aum", filters.min_aum);
      params.set("sort_by", filters.sort_by);
      params.set("limit", String(LIMIT));
      params.set("offset", String(offset));
      const token = localStorage.getItem("token") || "";
      const guestId = localStorage.getItem("guestId") || "";
      const res = await authenticatedFetch(`${API}/api/funds/screener?${params}`, {
        headers: { Authorization: `Bearer ${token}`, "X-Guest-ID": guestId },
      });
      if (res.ok) {
        const data = await res.json()
        setResults(data);
        setPage(offset);
        trackScreenerFilter(filters, data?.total_matches ?? 0)
        bumpSessionEngagement()
      } else {
        showError("Failed to fetch screener results. Please try again.");
      }
    } catch { showError("Network error — check your connection and try again."); } finally { setLoading(false); }
  };

  const displayed = results?.funds || [];

  return (
    <div className="max-w-6xl mx-auto p-4">
      <SEO path="/screener" />
      <h1 className="text-2xl font-bold mb-2" style={{ color: 'var(--text-primary)' }}>🔎 Fund Screener</h1>
      <p className="mb-4" style={{ color: 'var(--text-secondary)' }}>Filter and find the perfect mutual fund.</p>

      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3 mb-4">
        <div>
          <label className="text-xs font-medium mb-1 block" style={{ color: 'var(--text-secondary)' }} id="cat-label">Category</label>
          <select value={filters.category} onChange={e => setFilters({...filters, category: e.target.value})}
            aria-labelledby="cat-label"
            className="w-full p-2.5 border rounded-lg text-sm font-medium focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none transition-colors" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>
            <option value="">All Categories</option>
            {CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
          </select>
        </div>
        <div>
          <label className="text-xs font-medium mb-1 block" style={{ color: 'var(--text-secondary)' }} id="ret-label">Min 1Y Return (%)</label>
          <input type="number" value={filters.min_return_1y} onChange={e => setFilters({...filters, min_return_1y: e.target.value})}
            min="0" aria-labelledby="ret-label"
            placeholder="e.g. 10" className="w-full p-2.5 border rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none transition-colors" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} />
        </div>
        <div>
          <label className="text-xs font-medium mb-1 block" style={{ color: 'var(--text-secondary)' }} id="er-label">Max <JargonTip term="expense_ratio" inline>Expense Ratio</JargonTip> (%)</label>
          <input type="number" value={filters.max_expense_ratio} onChange={e => setFilters({...filters, max_expense_ratio: e.target.value})}
            min="0" step="0.1" aria-labelledby="er-label"
            placeholder="e.g. 1.0" className="w-full p-2.5 border rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none transition-colors" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} />
        </div>
        <div>
          <label className="text-xs font-medium mb-1 block" style={{ color: 'var(--text-secondary)' }} id="aum-label">Min <JargonTip term="aum" inline>AUM</JargonTip> (Cr)</label>
          <input type="number" value={filters.min_aum} onChange={e => setFilters({...filters, min_aum: e.target.value})}
            min="0" aria-labelledby="aum-label"
            placeholder="e.g. 500" className="w-full p-2.5 border rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none transition-colors" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }} />
        </div>
        <div>
          <label className="text-xs font-medium mb-1 block" style={{ color: 'var(--text-secondary)' }} id="sort-label">Sort By</label>
          <select value={filters.sort_by} onChange={e => setFilters({...filters, sort_by: e.target.value})}
            aria-labelledby="sort-label"
            className="w-full p-2.5 border rounded-lg text-sm font-medium focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none transition-colors" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>
            <option value="return_1y">1Y Return</option>
            <option value="return_3y">3Y Return</option>
            <option value="expense_ratio">Expense Ratio</option>
            <option value="aum">AUM</option>
            <option value="sharpe">Sharpe Ratio</option>
          </select>
        </div>
      </div>

      <button onClick={() => search(0)} disabled={loading} aria-label="Screen mutual funds"
        className="bg-blue-600 text-white px-6 py-2 rounded-lg hover:bg-blue-700 disabled:opacity-50 mb-4">
        {loading ? "Searching..." : "Screen Funds"}
      </button>

      {loading && !results && <SkeletonTable rows={6} cols={7} />}

      {results && (
        <div>
          <p className="text-sm mb-2" style={{ color: 'var(--text-secondary)' }}>{results.total_matches} funds found</p>
          <p className="text-xs text-center mb-1 md:hidden" style={{ color: 'var(--text-tertiary)' }}>👉 Scroll right to see all columns</p>
          <div className="overflow-x-auto rounded-lg border" style={{ borderColor: 'var(--border-primary)' }}>
            <table className="w-full text-sm min-w-[800px]" role="table">
              <thead><tr className="text-left" style={{ backgroundColor: 'var(--card-bg-hover)' }}>
                <th className="p-2 sticky left-0 min-w-[200px]" style={{ backgroundColor: 'var(--card-bg-hover)' }}>Fund</th><th className="p-2 whitespace-nowrap">Category</th><th className="p-2"><JargonTip term="cagr" inline>1Y</JargonTip></th><th className="p-2"><JargonTip term="cagr" inline>3Y</JargonTip></th><th className="p-2"><JargonTip term="expense_ratio" inline>ER</JargonTip></th><th className="p-2"><JargonTip term="aum" inline>AUM</JargonTip></th><th className="p-2"><JargonTip term="sharpe" inline>Sharpe</JargonTip></th><th className="p-2" style={{ color: '#b91c1c' }}><JargonTip term="max_drawdown" inline>⚠️ Max Loss</JargonTip></th>
              </tr></thead>
              <tbody>
                {displayed.map(f => (
                  <tr key={f.scheme_code}
                    onClick={() => navigate(`/fund/${f.scheme_code}`)}
                    tabIndex={0} role="button" aria-label={`View details for ${f.scheme_name}`}
                    onKeyDown={e => e.key === 'Enter' && navigate(`/fund/${f.scheme_code}`)}
                    className="border-b cursor-pointer transition-colors hover:brightness-95"
                    style={{ borderColor: 'var(--border-primary)' }}
                    onMouseEnter={e => e.currentTarget.style.backgroundColor = 'rgba(59,130,246,0.06)'}
                    onMouseLeave={e => e.currentTarget.style.backgroundColor = 'transparent'}>
                    <td className="p-2 font-medium text-blue-400 sticky left-0 min-w-[200px]" style={{ backgroundColor: 'var(--card-bg)' }} title={f.scheme_name}>{f.scheme_name?.substring(0, 55)}</td>
                    <td className="p-2 text-xs whitespace-nowrap">{f.category?.replace('Other Scheme - ', '').replace('Equity Scheme - ', '').replace('Debt Scheme - ', '').replace('Hybrid Scheme - ', '').substring(0, 25)}</td>
                    <td className="p-2" style={{ color: (f.returns?.["1Y"]||0) > 0 ? '#15803d' : '#b91c1c' }}>{f.returns?.["1Y"] != null ? `${Number(f.returns["1Y"]).toFixed(2)}%` : "—"}</td>
                    <td className="p-2">{f.returns?.["3Y"] != null ? `${Number(f.returns["3Y"]).toFixed(2)}%` : "—"}</td>
                    <td className="p-2">{f.expense_ratio != null ? `${Number(f.expense_ratio).toFixed(2)}%` : "—"}</td>
                    <td className="p-2 whitespace-nowrap">{f.aum_cr != null ? `₹${Number(f.aum_cr).toLocaleString('en-IN')} Cr` : "—"}</td>
                    <td className="p-2">{f.sharpe_ratio != null ? Number(f.sharpe_ratio).toFixed(2) : "—"}</td>
                    <td className="p-2 font-semibold" style={{ color: '#b91c1c' }}>{f.max_drawdown != null ? `${Number(f.max_drawdown).toFixed(1)}%` : "—"}</td>
                  </tr>
                ))}
                {displayed.length === 0 && <tr><td colSpan={8} className="p-8 text-center" style={{ color: 'var(--text-secondary)' }}>No funds match your filters. Try broadening your search.</td></tr>}
              </tbody>
            </table>
          </div>
          {results.total_matches > LIMIT && (
            <div className="flex gap-2 mt-3">
              <button disabled={page === 0} onClick={() => search(Math.max(0, page - LIMIT))}
                aria-label="Previous page"
                className="px-4 py-1 border rounded disabled:opacity-30" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>← Prev</button>
              <span className="text-sm py-1" style={{ color: 'var(--text-secondary)' }}>Page {Math.floor(page/LIMIT)+1}</span>
              <button disabled={page + LIMIT >= results.total_matches} onClick={() => search(page + LIMIT)}
                aria-label="Next page"
                className="px-4 py-1 border rounded disabled:opacity-30" style={{ borderColor: 'var(--border-primary)', color: 'var(--text-primary)' }}>Next →</button>
            </div>
          )}
        </div>
      )}
      <MarketDisclaimer compact />
    </div>
  );
}
