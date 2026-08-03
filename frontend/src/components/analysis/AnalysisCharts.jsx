import { memo } from 'react'
import {
  PieChart, Pie, Cell, BarChart, Bar, XAxis, YAxis, CartesianGrid,
  Tooltip as RTooltip, ResponsiveContainer, ScatterChart, Scatter,
  AreaChart, Area,
} from 'recharts'
import { COLORS } from './analysisUtils'

export const SectorPie = memo(function SectorPie({ sectors, inferred }) {
  if (!sectors?.length) return (
    <div className="rounded-lg p-4 text-center" style={{ backgroundColor: 'var(--card-bg)' }}>
      <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>Sector allocation data not available.</p>
      <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>Sector data requires detailed fund portfolio information from external sources. Try refreshing fund data from the Explorer page.</p>
    </div>
  )
  // Group small sectors (<3%) into "Others"
  const raw = sectors.map((s) => ({ name: s.sector, value: s.weight ?? s.percentage ?? 0 })).sort((a, b) => b.value - a.value)
  const threshold = 3
  const major = raw.filter((s) => s.value >= threshold)
  const minor = raw.filter((s) => s.value < threshold)
  const othersTotal = minor.reduce((sum, s) => sum + s.value, 0)
  const data = [...major]
  if (othersTotal > 0) data.push({ name: 'Others', value: Number(othersTotal.toFixed(1)) })
  const isInferred = inferred
  return (
    <div>
      {isInferred && (
        <div className="mb-2">
          <span className="rounded-full px-2 py-0.5 text-xs font-semibold" style={{ background: 'rgba(59,130,246,0.15)', color: 'var(--text-secondary)' }}>Estimated from fund categories</span>
        </div>
      )}
      <div className="flex flex-col gap-4 md:flex-row md:items-start">
        {/* Pie chart */}
        <div className={minor.length > 0 ? 'w-full md:w-3/5' : 'w-full'}>
          <ResponsiveContainer width="100%" height={300}>
            <PieChart>
              <Pie data={data} dataKey="value" nameKey="name" cx="50%" cy="50%" innerRadius={50} outerRadius={100} paddingAngle={2}
                label={({ name, value }) => `${value.toFixed(1)}%`} labelLine={{ strokeWidth: 1 }}>
                {data.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
              </Pie>
              <RTooltip formatter={(v, _, p) => [`${v.toFixed(2)}%`, p.payload.name]} />
            </PieChart>
          </ResponsiveContainer>
          {/* Custom legend below chart */}
          <div className="mt-1 flex flex-wrap justify-center gap-x-3 gap-y-1 px-2">
            {data.map((d, i) => (
              <div key={i} className="flex items-center gap-1 text-xs">
                <span className="inline-block h-2.5 w-2.5 rounded-sm flex-shrink-0" style={{ backgroundColor: COLORS[i % COLORS.length] }} />
                <span style={{ color: 'var(--text-secondary)' }}>{d.name} ({d.value}%)</span>
              </div>
            ))}
          </div>
        </div>

        {/* Others breakdown table */}
        {minor.length > 0 && (
          <div className="w-full md:w-2/5">
            <div className="rounded-xl border" style={{ borderColor: 'var(--border-primary)', backgroundColor: 'var(--card-bg)' }}>
              <div className="border-b px-4 py-2.5" style={{ borderColor: 'var(--border-primary)' }}>
                <h4 className="text-base font-semibold" style={{ color: 'var(--text-secondary)' }}>
                  "Others" Breakdown
                  <span className="ml-2 rounded-full px-2 py-0.5 text-xs font-bold" style={{ background: 'rgba(99,102,241,0.15)', color: 'var(--text-secondary)' }}>{othersTotal.toFixed(1)}%</span>
                </h4>
                <p className="text-xs mt-0.5" style={{ color: 'var(--text-secondary)' }}>Sectors each under {threshold}% of your portfolio</p>
              </div>
              <div className="max-h-[240px] overflow-y-auto">
                <table className="w-full text-xs">
                  <thead className="sticky top-0" style={{ backgroundColor: 'var(--card-bg-hover)' }}>
                    <tr>
                      <th className="px-4 py-1.5 text-left font-medium" style={{ color: 'var(--text-secondary)' }}>Sector</th>
                      <th className="px-4 py-1.5 text-right font-medium" style={{ color: 'var(--text-secondary)' }}>Weight</th>
                    </tr>
                  </thead>
                  <tbody>
                    {minor.map((s, i) => (
                      <tr key={i} className="border-t" style={{ borderColor: 'var(--border-primary)' }}>
                        <td className="px-4 py-1.5" style={{ color: 'var(--text-secondary)' }}>{s.name}</td>
                        <td className="px-4 py-1.5 text-right font-medium" style={{ color: 'var(--text-secondary)' }}>{s.value.toFixed(2)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </div>

      {sectors.some((s) => (
        (s.sector || '').trim().toLowerCase() !== 'unclassified'
        && (s.weight ?? s.percentage ?? 0) > 30
      )) && (
        <p className="mt-2 text-sm font-semibold text-amber-600">⚠️ Sector concentration above 30% detected — consider diversifying.</p>
      )}
    </div>
  )
})

export const MarketCapBar = memo(function MarketCapBar({ distribution }) {
  if (!distribution) return (
    <div className="rounded-lg p-4 text-center" style={{ backgroundColor: 'var(--card-bg)' }}>
      <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>Market cap distribution data not available.</p>
      <p className="text-xs mt-1" style={{ color: 'var(--text-secondary)' }}>Market cap data requires detailed fund portfolio information. Try refreshing fund data from the Explorer page.</p>
    </div>
  )
  // Filter to only numeric entries for the chart (exclude classification and _inferred)
  const entries = Object.entries(distribution).filter(([k, v]) => typeof v === 'number' && v > 0 && k !== '_inferred')
  if (!entries.length) return (
    <div className="rounded-lg p-4 text-center" style={{ backgroundColor: 'var(--card-bg)' }}>
      <p className="text-sm" style={{ color: 'var(--text-secondary)' }}>No market cap data available.</p>
    </div>
  )
  const data = entries.map(([name, value]) => ({
    name: name.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
    value: Number(value),
  }))
  const large = distribution.large_cap ?? distribution.Large ?? distribution.large ?? 0
  const badge = large >= 70 ? 'Conservative' : large >= 40 ? 'Moderate' : 'Aggressive'
  const badgeStyle = badge === 'Conservative'
    ? { background: 'rgba(34,197,94,0.15)', color: '#22c55e' }
    : badge === 'Moderate'
      ? { background: 'rgba(234,179,8,0.15)', color: '#eab308' }
      : { background: 'rgba(239,68,68,0.15)', color: '#ef4444' }
  const isInferred = distribution._inferred
  return (
    <div>
      <div className="mb-3 flex items-center gap-2">
        <span className="inline-block rounded-full px-3 py-1 text-xs font-semibold" style={badgeStyle}>{badge}</span>
        {isInferred && (
          <span className="rounded-full px-2 py-0.5 text-xs font-semibold" style={{ background: 'rgba(59,130,246,0.15)', color: 'var(--text-secondary)' }}>Estimated from fund categories</span>
        )}
      </div>
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={data}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="name" /><YAxis unit="%" />
          <RTooltip formatter={(v) => `${v.toFixed(1)}%`} />
          <Bar dataKey="value" fill="#6366f1" radius={[6, 6, 0, 0]} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
})

export const RiskReturnScatter = memo(function RiskReturnScatter({ funds }) {
  if (!funds?.length) return null
  const validFunds = funds.filter((f) => (f.std_dev ?? f.risk ?? 0) > 0 || (f.return_pct ?? f.return ?? 0) > 0)
  if (!validFunds.length) return <p style={{ color: 'var(--text-secondary)' }}>Insufficient data for risk-return analysis.</p>
  const chartData = validFunds.map((f, i) => ({
    name: f.name || f.scheme_name || 'Unknown',
    shortName: (f.name || f.scheme_name || 'Unknown')
      .replace(/^(SBI|HDFC|ICICI Prudential|Axis|Kotak|Nippon India|Tata|Aditya Birla Sun Life|UTI|DSP|Motilal Oswal|Invesco India|Mirae Asset|Parag Parikh|NJ|Canara Robeco|Franklin Templeton|Edelweiss|HSBC|Bandhan|Sundaram|Union|PGIM India|Baroda BNP Paribas|Mahindra Manulife|ITI|Quant|JM|LIC MF|Bank of India|Navi|360 ONE|Groww|Bajaj Finserv|Samco|Trust|Zerodha|WhiteOak Capital)\s*/i, '')
      .replace(/\s*-\s*(Regular|Direct)\s*(Plan|Growth|Option).*$/i, '')
      .replace(/\s*Fund\s*$/i, ''),
    risk: f.std_dev ?? f.risk ?? 0,
    returnPct: f.return_pct ?? f.return ?? f.returns ?? 0,
    category: f.category || 'Unknown',
    color: COLORS[i % COLORS.length],
  }))

  const CustomTooltip = ({ active, payload }) => {
    if (!active || !payload?.length) return null
    const d = payload[0].payload
    return (
      <div className="rounded-lg border p-2 text-xs shadow-lg" style={{ backgroundColor: 'var(--card-bg)', borderColor: 'var(--border-primary)' }}>
        <p className="font-semibold" style={{ color: 'var(--text-primary)' }}>{d.name}</p>
        <p style={{ color: 'var(--text-secondary)' }}>{d.category}</p>
        <p>Risk: <span className="font-medium">{d.risk.toFixed(2)}%</span></p>
        <p>Return: <span className="font-medium">{d.returnPct.toFixed(2)}%</span></p>
      </div>
    )
  }

  return (
    <div>
      <ResponsiveContainer width="100%" height={320}>
        <ScatterChart margin={{ top: 10, right: 20, bottom: 10, left: 10 }}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="risk" name="Risk (Std Dev)" unit="%" type="number" tick={{ fontSize: 11 }}
            label={{ value: 'Risk (Std Dev) →', position: 'insideBottomRight', offset: -5, fontSize: 11, fill: '#9ca3af' }} />
          <YAxis dataKey="returnPct" name="Return" unit="%" type="number" tick={{ fontSize: 11 }}
            label={{ value: 'Return ↑', angle: -90, position: 'insideLeft', offset: 10, fontSize: 11, fill: '#9ca3af' }} />
          <RTooltip content={<CustomTooltip />} />
          {chartData.map((d, i) => (
            <Scatter key={i} name={d.shortName} data={[d]} fill={d.color} r={7}>
              <Cell fill={d.color} />
            </Scatter>
          ))}
        </ScatterChart>
      </ResponsiveContainer>
      {/* Custom fund legend */}
      <div className="mt-2 flex flex-wrap justify-center gap-x-4 gap-y-1.5 px-2">
        {chartData.map((d, i) => (
          <div key={i} className="flex items-center gap-1.5 text-xs" title={d.name}>
            <span className="inline-block h-3 w-3 rounded-full flex-shrink-0" style={{ backgroundColor: d.color }} />
            <span style={{ color: 'var(--text-secondary)' }}>{d.shortName}</span>
          </div>
        ))}
      </div>
      <p className="mt-2 text-center text-xs" style={{ color: 'var(--text-secondary)' }}>Ideal funds: top-left (high return, low risk)</p>
    </div>
  )
})

export function CorrelationMatrix({ similarities }) {
  if (!similarities?.length) return null;

  const funds = [...new Set(similarities.flatMap(s => [s.fund_a, s.fund_b]))];
  if (funds.length < 2 || funds.length > 10) return null;

  const matrix = {};
  funds.forEach(f => { matrix[f] = {}; funds.forEach(g => { matrix[f][g] = f === g ? 1.0 : 0; }); });
  similarities.forEach(s => {
    matrix[s.fund_a][s.fund_b] = s.correlation ?? 0;
    matrix[s.fund_b][s.fund_a] = s.correlation ?? 0;
  });

  const cellStyle = (v) => {
    if (v >= 0.9) return { background: 'rgba(239,68,68,0.25)', color: 'var(--text-primary)' };
    if (v >= 0.7) return { background: 'rgba(245,158,11,0.2)', color: 'var(--text-primary)' };
    if (v >= 0.4) return { background: 'rgba(234,179,8,0.12)', color: 'var(--text-primary)' };
    if (v >= 0) return { background: 'rgba(34,197,94,0.12)', color: 'var(--text-primary)' };
    return { background: 'rgba(59,130,246,0.12)', color: 'var(--text-primary)' };
  };

  const shortName = (n) => n.length > 20 ? n.slice(0, 18) + '…' : n;

  return (
    <div className="mt-6">
      <h4 className="text-base font-bold mb-3" style={{ color: 'var(--text-primary)' }}>📊 Fund Correlation Matrix</h4>
      <p className="text-sm mb-3" style={{ color: 'var(--text-secondary)' }}>Red = highly correlated (may be redundant). Green = low correlation (good diversification).</p>
      <div className="overflow-x-auto">
        <table className="text-xs border-collapse">
          <thead>
            <tr>
              <th className="p-2"></th>
              {funds.map(f => <th key={f} className="p-2 font-semibold max-w-[80px] truncate" style={{ color: 'var(--text-secondary)' }} title={f}>{shortName(f)}</th>)}
            </tr>
          </thead>
          <tbody>
            {funds.map(row => (
              <tr key={row}>
                <td className="p-2 font-semibold max-w-[100px] truncate" style={{ color: 'var(--text-secondary)' }} title={row}>{shortName(row)}</td>
                {funds.map(col => (
                  <td key={col} className="p-2 text-center font-mono font-bold rounded" style={cellStyle(matrix[row][col])}>
                    {row === col ? '—' : (matrix[row][col] * 100).toFixed(0) + '%'}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// Rolling returns line chart — computes 1-year rolling returns from NAV history
export const RollingReturnsChart = memo(function RollingReturnsChart({ navHistory }) {
  if (!navHistory?.length || navHistory.length < 260) return null
  const sorted = [...navHistory].sort((a, b) => a.date.localeCompare(b.date))
  const window = 252 // ~1 trading year
  const data = []
  const step = Math.max(1, Math.floor((sorted.length - window) / 200))
  for (let i = window; i < sorted.length; i += step) {
    const ret = ((sorted[i].nav / sorted[i - window].nav) - 1) * 100
    data.push({ date: sorted[i].date, return_pct: Math.round(ret * 100) / 100 })
  }
  if (data.length < 10) return null
  return (
    <div className="mt-4">
      <h4 className="text-base font-bold mb-1" style={{ color: 'var(--text-primary)' }}>📊 Rolling 1-Year Returns</h4>
      <p className="text-sm mb-3" style={{ color: 'var(--text-secondary)' }}>Shows annualized returns at each point. Higher consistency = less variation in the line.</p>
      <ResponsiveContainer width="100%" height={220}>
        <AreaChart data={data} margin={{ top: 5, right: 20, bottom: 5, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis dataKey="date" tick={false} />
          <YAxis tickFormatter={v => v + '%'} />
          <RTooltip formatter={v => v.toFixed(2) + '%'} />
          <defs>
            <linearGradient id="rollGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="#6366f1" stopOpacity={0.3} />
              <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
            </linearGradient>
          </defs>
          <Area type="monotone" dataKey="return_pct" stroke="#6366f1" fill="url(#rollGrad)" />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
})

export function DrawdownChart({ navHistory }) {
  if (!navHistory?.length || navHistory.length < 30) return null;

  const sorted = [...navHistory].sort((a, b) => a.date.localeCompare(b.date));

  let peak = 0;
  const data = sorted.map(p => {
    const nav = p.nav;
    peak = Math.max(peak, nav);
    const dd = peak > 0 ? ((nav - peak) / peak) * 100 : 0;
    return { date: p.date, drawdown: Math.round(dd * 100) / 100 };
  });

  const step = Math.max(1, Math.floor(data.length / 200));
  const sampled = data.filter((_, i) => i % step === 0);

  return (
    <div className="mt-4">
      <h4 className="text-base font-bold mb-1" style={{ color: 'var(--text-primary)' }}>📉 Drawdown Chart</h4>
      <p className="text-sm mb-3" style={{ color: 'var(--text-secondary)' }}>Shows how far the portfolio fell from its peak at each point. Deeper dips = higher risk experienced.</p>
      <ResponsiveContainer width="100%" height={200}>
        <AreaChart data={sampled} margin={{ top: 5, right: 20, bottom: 5, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis dataKey="date" tick={false} />
          <YAxis tickFormatter={v => v + '%'} domain={['auto', 0]} />
          <RTooltip formatter={v => v.toFixed(2) + '%'} labelFormatter={l => l} />
          <Area type="monotone" dataKey="drawdown" stroke="#ef4444" fill="#fecaca" fillOpacity={0.6} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
