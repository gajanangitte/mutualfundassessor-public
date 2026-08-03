/**
 * Zero-dependency export helpers — CSV, PDF (print), and PNG (canvas).
 *
 * The pure builders (buildCSV, holdingsToCSV, portfolioSummary) are exported
 * separately from the DOM side-effects (downloadText, exportReportPDF,
 * exportSummaryPNG) so they can be unit-tested without a browser.
 */

// ── CSV ────────────────────────────────────────────────────────────────────

/** Escape a single CSV cell per RFC-4180 (quote if it contains , " or newline). */
export function csvCell(value) {
  if (value === null || value === undefined) return ''
  const s = String(value)
  if (/[",\n\r]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`
  }
  return s
}

/** Build a CSV string from a header array and an array of row arrays. */
export function buildCSV(headers, rows) {
  const lines = [headers.map(csvCell).join(',')]
  for (const row of rows) {
    lines.push(row.map(csvCell).join(','))
  }
  return lines.join('\r\n')
}

/** Convert portfolio holdings into a CSV string with computed current value & gain. */
export function holdingsToCSV(holdings) {
  const headers = [
    'Scheme Code', 'Scheme Name', 'Category', 'Units', 'Purchase NAV',
    'Current NAV', 'Invested Amount', 'Current Value', 'Gain', 'Gain %',
    'Type', 'SIP Amount', 'Purchase Date',
  ]
  const rows = (holdings || []).map((h) => {
    const units = Number(h.units) || 0
    const invested = Number(h.invested_amount) || 0
    const currentValue = h.current_value != null
      ? Number(h.current_value)
      : (h.current_nav != null && units ? Number(h.current_nav) * units : null)
    const gain = currentValue != null ? currentValue - invested : null
    const gainPct = gain != null && invested > 0 ? (gain / invested) * 100 : null
    return [
      h.scheme_code ?? '',
      h.scheme_name ?? '',
      h.category ?? '',
      units || '',
      h.purchase_nav ?? '',
      h.current_nav ?? '',
      invested || '',
      currentValue != null ? Math.round(currentValue * 100) / 100 : '',
      gain != null ? Math.round(gain * 100) / 100 : '',
      gainPct != null ? Math.round(gainPct * 100) / 100 : '',
      h.is_sip ? 'SIP' : 'Lumpsum',
      h.is_sip && h.sip_amount ? h.sip_amount : '',
      h.purchase_date ? String(h.purchase_date).slice(0, 10) : '',
    ]
  })
  return buildCSV(headers, rows)
}

// ── Portfolio summary (pure) ────────────────────────────────────────────────

/** Compute portfolio totals from holdings — shared by PDF/PNG exporters. */
export function portfolioSummary(holdings) {
  const list = holdings || []
  const totalInvested = list.reduce((s, h) => s + (Number(h.invested_amount) || 0), 0)
  const totalCurrent = list.reduce((s, h) => {
    if (h.current_value != null) return s + Number(h.current_value)
    if (h.current_nav != null && h.units) return s + Number(h.current_nav) * Number(h.units)
    return s + (Number(h.invested_amount) || 0)
  }, 0)
  const gain = totalCurrent - totalInvested
  const gainPct = totalInvested > 0 ? (gain / totalInvested) * 100 : 0
  return {
    fundCount: list.length,
    totalInvested: Math.round(totalInvested * 100) / 100,
    totalCurrent: Math.round(totalCurrent * 100) / 100,
    gain: Math.round(gain * 100) / 100,
    gainPct: Math.round(gainPct * 100) / 100,
  }
}

// ── DOM side-effects ─────────────────────────────────────────────────────────

const INR = (n) => '₹' + Number(n || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })

/** Trigger a browser download of arbitrary text content. */
export function downloadText(filename, content, mime = 'text/csv;charset=utf-8') {
  const blob = new Blob(['\uFEFF' + content], { type: mime })  // BOM → Excel opens UTF-8 cleanly
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

const stamp = () => new Date().toISOString().slice(0, 10)

/** Export portfolio holdings as a CSV file. Returns the CSV string (for tests). */
export function exportHoldingsCSV(holdings, filename) {
  const csv = holdingsToCSV(holdings)
  downloadText(filename || `portfolio_${stamp()}.csv`, csv)
  return csv
}

/** Export a generic table (headers + rows) as CSV. */
export function exportTableCSV(filename, headers, rows) {
  const csv = buildCSV(headers, rows)
  downloadText(filename, csv)
  return csv
}

/**
 * Open a clean, branded print window and trigger the browser's print dialog
 * (→ "Save as PDF"). Reliable and dependency-free, unlike printing the whole
 * app UI. `sectionsHtml` is trusted app-generated HTML.
 */
export function exportReportPDF(title, sectionsHtml, subtitle = '') {
  const win = window.open('', '_blank', 'width=900,height=1000')
  if (!win) {
    // Popup blocked — fall back to printing the current page.
    window.print()
    return false
  }
  const doc = `<!doctype html><html><head><meta charset="utf-8"><title>${title}</title>
  <style>
    * { box-sizing: border-box; }
    body { font-family: -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif; color: #111827; margin: 0; padding: 32px; }
    .brand { display:flex; justify-content:space-between; align-items:flex-end; border-bottom:3px solid #4f46e5; padding-bottom:12px; margin-bottom:20px; }
    .brand h1 { font-size: 22px; margin: 0; color:#4f46e5; }
    .brand .sub { font-size: 12px; color:#6b7280; }
    h2 { font-size: 15px; margin: 22px 0 8px; color:#374151; }
    table { width:100%; border-collapse: collapse; font-size: 12px; margin-bottom: 12px; }
    th, td { text-align:left; padding:6px 8px; border-bottom:1px solid #e5e7eb; }
    th { background:#f9fafb; }
    td.num, th.num { text-align:right; }
    .cards { display:flex; gap:12px; flex-wrap:wrap; margin-bottom: 8px; }
    .card { flex:1; min-width:120px; border:1px solid #e5e7eb; border-radius:10px; padding:10px 12px; }
    .card .label { font-size:11px; color:#6b7280; }
    .card .value { font-size:18px; font-weight:700; }
    .pos { color:#16a34a; } .neg { color:#dc2626; }
    .disclaimer { margin-top:24px; font-size:10px; color:#9ca3af; border-top:1px solid #e5e7eb; padding-top:8px; }
    @page { margin: 1.2cm; size: A4; }
  </style></head>
  <body>
    <div class="brand"><h1>📊 Mutual Fund Assessor</h1><div class="sub">${subtitle || title}<br>Generated ${new Date().toLocaleString('en-IN')}</div></div>
    ${sectionsHtml}
    <div class="disclaimer">Educational &amp; informational purposes only. Not investment advice; not SEBI-registered. Scores are algorithmic, based on historical NAV data. Past performance does not guarantee future returns.</div>
    <script>window.onload = function(){ setTimeout(function(){ window.print(); }, 250); };</script>
  </body></html>`
  win.document.open()
  win.document.write(doc)
  win.document.close()
  return true
}

/** Build the HTML body for a portfolio PDF report. */
export function portfolioReportHTML(holdings) {
  const s = portfolioSummary(holdings)
  const gainClass = s.gain >= 0 ? 'pos' : 'neg'
  const cards = `<div class="cards">
    <div class="card"><div class="label">Total Invested</div><div class="value">${INR(s.totalInvested)}</div></div>
    <div class="card"><div class="label">Current Value</div><div class="value">${INR(s.totalCurrent)}</div></div>
    <div class="card"><div class="label">Total Gain/Loss</div><div class="value ${gainClass}">${INR(s.gain)} (${s.gainPct}%)</div></div>
    <div class="card"><div class="label">Funds</div><div class="value">${s.fundCount}</div></div>
  </div>`
  const rows = (holdings || []).map((h) => {
    const units = Number(h.units) || 0
    const invested = Number(h.invested_amount) || 0
    const cv = h.current_value != null ? Number(h.current_value) : (h.current_nav != null && units ? Number(h.current_nav) * units : invested)
    const g = cv - invested
    return `<tr>
      <td>${h.scheme_name || h.scheme_code || ''}</td>
      <td class="num">${units.toFixed(3)}</td>
      <td class="num">${INR(invested)}</td>
      <td class="num">${INR(cv)}</td>
      <td class="num ${g >= 0 ? 'pos' : 'neg'}">${INR(g)}</td>
      <td>${h.is_sip ? 'SIP' : 'Lump'}</td>
    </tr>`
  }).join('')
  return `${cards}
    <h2>Holdings (${s.fundCount})</h2>
    <table><thead><tr><th>Fund</th><th class="num">Units</th><th class="num">Invested</th><th class="num">Value</th><th class="num">Gain</th><th>Type</th></tr></thead>
    <tbody>${rows || '<tr><td colspan="6">No holdings</td></tr>'}</tbody></table>`
}

/** Export the portfolio as a PDF (print window). */
export function exportPortfolioPDF(holdings) {
  return exportReportPDF('Portfolio Report — Mutual Fund Assessor', portfolioReportHTML(holdings), 'Portfolio Report')
}

/**
 * Draw a shareable portfolio summary card to a canvas and download it as PNG.
 * Zero-dependency — no html2canvas needed.
 */
export function exportSummaryPNG(holdings, filename) {
  const s = portfolioSummary(holdings)
  const W = 1080, H = 620
  const canvas = document.createElement('canvas')
  canvas.width = W; canvas.height = H
  const ctx = canvas.getContext('2d')

  // Gradient background
  const grad = ctx.createLinearGradient(0, 0, W, H)
  grad.addColorStop(0, '#4f46e5'); grad.addColorStop(0.5, '#7c3aed'); grad.addColorStop(1, '#a855f7')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, W, H)

  // Card
  ctx.fillStyle = 'rgba(255,255,255,0.97)'
  roundRect(ctx, 48, 48, W - 96, H - 96, 24); ctx.fill()

  ctx.fillStyle = '#4f46e5'
  ctx.font = 'bold 40px -apple-system, Segoe UI, Roboto, Arial'
  ctx.fillText('📊 My Portfolio', 88, 130)
  ctx.fillStyle = '#6b7280'
  ctx.font = '20px -apple-system, Segoe UI, Roboto, Arial'
  ctx.fillText('Mutual Fund Assessor · ' + new Date().toLocaleDateString('en-IN'), 88, 166)

  const metrics = [
    ['Total Invested', INR(s.totalInvested), '#111827'],
    ['Current Value', INR(s.totalCurrent), '#2563eb'],
    ['Gain / Loss', `${INR(s.gain)} (${s.gainPct}%)`, s.gain >= 0 ? '#16a34a' : '#dc2626'],
    ['Funds', String(s.fundCount), '#7c3aed'],
  ]
  let y = 250
  for (const [label, value, color] of metrics) {
    ctx.fillStyle = '#6b7280'
    ctx.font = '22px -apple-system, Segoe UI, Roboto, Arial'
    ctx.fillText(label, 88, y)
    ctx.fillStyle = color
    ctx.font = 'bold 34px -apple-system, Segoe UI, Roboto, Arial'
    ctx.textAlign = 'right'
    ctx.fillText(value, W - 88, y)
    ctx.textAlign = 'left'
    y += 76
  }

  ctx.fillStyle = '#9ca3af'
  ctx.font = '16px -apple-system, Segoe UI, Roboto, Arial'
  ctx.fillText('Educational only · Not investment advice · mutualfundassessor.web.app', 88, H - 80)

  return new Promise((resolve) => {
    canvas.toBlob((blob) => {
      if (!blob) { resolve(false); return }
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename || `portfolio_${stamp()}.png`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      setTimeout(() => URL.revokeObjectURL(url), 1000)
      resolve(true)
    }, 'image/png')
  })
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath()
  ctx.moveTo(x + r, y)
  ctx.arcTo(x + w, y, x + w, y + h, r)
  ctx.arcTo(x + w, y + h, x, y + h, r)
  ctx.arcTo(x, y + h, x, y, r)
  ctx.arcTo(x, y, x + w, y, r)
  ctx.closePath()
}

// ── Shareable per-fund scorecard (PNG for social) ────────────────────────────

/** Verdict → hex colour, matching the Explorer badge palette. */
export const VERDICT_COLORS = {
  Excellent: '#15803d',
  Good: '#047857',
  Average: '#a16207',
  'Below Average': '#c2410c',
  'Insufficient Data': '#6b7280',
}

export function verdictColor(verdict) {
  return VERDICT_COLORS[verdict] || '#b91c1c'
}

function signedPct(v) {
  if (v == null || Number.isNaN(Number(v))) return { text: '—', tone: 'neutral' }
  const n = Number(v)
  return { text: (n >= 0 ? '+' : '') + n.toFixed(1) + '%', tone: n >= 0 ? 'pos' : 'neg' }
}

/**
 * Pure display model for a fund scorecard image. Separated from the canvas
 * drawing so it can be unit-tested without a browser. Never fabricates a
 * score: an Insufficient-Data or missing rating yields hasScore=false.
 */
export function fundScorecardModel(fund = {}, rating = {}) {
  const insufficient = rating.verdict === 'Insufficient Data' || rating.overall_score == null
  const score = insufficient ? null : Number(rating.overall_score)
  const r1 = signedPct(fund.return_1y)
  const r3 = signedPct(fund.return_3y)
  const r5 = signedPct(fund.return_5y)
  const metrics = [
    { label: '1Y Return', value: r1.text, tone: r1.tone },
    { label: '3Y Return (p.a.)', value: r3.text, tone: r3.tone },
    { label: '5Y Return (p.a.)', value: r5.text, tone: r5.tone },
    { label: 'Expense Ratio', value: fund.expense_ratio != null ? Number(fund.expense_ratio).toFixed(2) + '%' : '—', tone: 'neutral' },
    { label: 'AUM', value: fund.aum_cr != null ? '₹' + Number(fund.aum_cr).toLocaleString('en-IN') + ' Cr' : '—', tone: 'neutral' },
    { label: 'Max Loss (drawdown)', value: fund.max_drawdown != null ? Number(fund.max_drawdown).toFixed(1) + '%' : '—', tone: fund.max_drawdown != null ? 'neg' : 'neutral' },
  ]
  return {
    name: fund.scheme_name || 'Mutual Fund',
    category: [fund.category, fund.sub_category].filter(Boolean).join(' · '),
    scoreText: score == null ? '—' : score.toFixed(1),
    hasScore: score != null,
    verdict: rating.verdict || 'Not yet rated',
    verdictColor: verdictColor(rating.verdict),
    metrics,
  }
}

function loadImage(src) {
  return new Promise((resolve) => {
    try {
      const img = new Image()
      img.onload = () => resolve(img)
      img.onerror = () => resolve(null)
      img.src = src
    } catch { resolve(null) }
  })
}

function hexToRgba(hex, a) {
  const m = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(hex || '')
  if (!m) return `rgba(107,114,128,${a})`
  return `rgba(${parseInt(m[1], 16)},${parseInt(m[2], 16)},${parseInt(m[3], 16)},${a})`
}

function wrapText(ctx, text, maxWidth, maxLines) {
  const words = String(text || '').trim().split(/\s+/)
  const lines = []
  let cur = ''
  for (const w of words) {
    const test = cur ? cur + ' ' + w : w
    if (ctx.measureText(test).width > maxWidth && cur) {
      lines.push(cur)
      cur = w
      if (lines.length === maxLines) break
    } else {
      cur = test
    }
  }
  if (lines.length < maxLines && cur) lines.push(cur)
  if (lines.length === maxLines && lines.join(' ').length < String(text).trim().length) {
    let last = lines[maxLines - 1]
    while (last && ctx.measureText(last + '…').width > maxWidth) last = last.slice(0, -1)
    lines[maxLines - 1] = last.replace(/\s+$/, '') + '…'
  }
  return lines
}

function drawFundScorecard(ctx, W, H, m, logo) {
  const F = (weight, size) => `${weight} ${size}px -apple-system, "Segoe UI", Roboto, Arial, sans-serif`

  const grad = ctx.createLinearGradient(0, 0, W, H)
  grad.addColorStop(0, '#4f46e5'); grad.addColorStop(0.55, '#7c3aed'); grad.addColorStop(1, '#a855f7')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, W, H)

  const pad = 44
  ctx.fillStyle = '#ffffff'
  roundRect(ctx, pad, pad, W - pad * 2, H - pad * 2, 30); ctx.fill()

  const L = 92
  const R = W - 92

  if (logo) {
    ctx.save()
    roundRect(ctx, L, 84, 76, 76, 18); ctx.clip()
    ctx.drawImage(logo, L, 84, 76, 76)
    ctx.restore()
  }
  const brandX = L + (logo ? 96 : 0)
  ctx.textAlign = 'left'
  ctx.fillStyle = '#4f46e5'
  ctx.font = F('bold', 36)
  ctx.fillText('Mutual Fund Assessor', brandX, 122)
  ctx.fillStyle = '#6b7280'
  ctx.font = F('normal', 21)
  ctx.fillText('Free fund scoring · No login · No ads', brandX, 152)

  ctx.strokeStyle = '#e5e7eb'; ctx.lineWidth = 2
  ctx.beginPath(); ctx.moveTo(L, 196); ctx.lineTo(R, 196); ctx.stroke()

  ctx.fillStyle = '#111827'
  ctx.font = F('bold', 46)
  const nameLines = wrapText(ctx, m.name, R - L, 3)
  let ny = 258
  for (const line of nameLines) { ctx.fillText(line, L, ny); ny += 58 }

  if (m.category) {
    ctx.fillStyle = '#4f46e5'
    ctx.font = F('600', 24)
    ctx.fillText(m.category, L, ny + 2)
    ny += 44
  }

  const heroTop = Math.max(ny + 20, 430)
  const heroH = 220
  ctx.fillStyle = hexToRgba(m.verdictColor, 0.10)
  roundRect(ctx, L, heroTop, R - L, heroH, 24); ctx.fill()
  ctx.strokeStyle = hexToRgba(m.verdictColor, 0.35); ctx.lineWidth = 2
  roundRect(ctx, L, heroTop, R - L, heroH, 24); ctx.stroke()

  ctx.fillStyle = '#6b7280'
  ctx.font = F('600', 22)
  ctx.fillText('OVERALL SCORE', L + 44, heroTop + 52)
  ctx.fillStyle = m.verdictColor
  ctx.font = F('bold', 120)
  ctx.fillText(m.scoreText, L + 40, heroTop + 168)
  const sw = ctx.measureText(m.scoreText).width
  ctx.fillStyle = '#9ca3af'
  ctx.font = F('bold', 44)
  ctx.fillText('/10', L + 52 + sw, heroTop + 168)

  ctx.textAlign = 'right'
  ctx.fillStyle = '#6b7280'
  ctx.font = F('600', 22)
  ctx.fillText('VERDICT', R - 44, heroTop + 52)
  ctx.fillStyle = m.verdictColor
  ctx.font = F('bold', 46)
  const vLines = wrapText(ctx, m.verdict, (R - L) / 2 - 40, 2)
  let vy = heroTop + 116
  for (const line of vLines) { ctx.fillText(line, R - 44, vy); vy += 52 }
  ctx.textAlign = 'left'

  const colX = [L, L + (R - L) / 2 + 12]
  const gridTop = heroTop + heroH + 62
  const rowH = 132
  const toneColor = (t) => t === 'pos' ? '#16a34a' : t === 'neg' ? '#dc2626' : '#111827'
  m.metrics.forEach((metric, i) => {
    const x = colX[i % 2]
    const y = gridTop + Math.floor(i / 2) * rowH
    ctx.fillStyle = '#6b7280'
    ctx.font = F('600', 22)
    ctx.fillText(metric.label, x, y)
    ctx.fillStyle = toneColor(metric.tone)
    ctx.font = F('bold', 40)
    ctx.fillText(metric.value, x, y + 48)
  })

  const fy = H - pad - 66
  ctx.strokeStyle = '#e5e7eb'; ctx.lineWidth = 2
  ctx.beginPath(); ctx.moveTo(L, fy - 22); ctx.lineTo(R, fy - 22); ctx.stroke()
  ctx.fillStyle = '#9ca3af'
  ctx.font = F('normal', 18)
  ctx.fillText('Educational only · Not investment advice · Scores are algorithmic, from historical NAV data.', L, fy + 4)
  ctx.fillStyle = '#4f46e5'
  ctx.font = F('bold', 24)
  ctx.fillText('mutualfundassessor.web.app', L, fy + 40)
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/**
 * Build the scorecard canvas for a fund (loads the brand logo, draws all
 * layers). Shared by the PNG export and the data-URL preview helper.
 */
async function buildScorecardCanvas(fund, rating) {
  const model = fundScorecardModel(fund, rating)
  const W = 1080, H = 1350
  const canvas = document.createElement('canvas')
  canvas.width = W; canvas.height = H
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  const logo = await loadImage('/conch.png')
  drawFundScorecard(ctx, W, H, model, logo)
  return canvas
}

/** Render the fund scorecard to a PNG data URL (no download). */
export async function renderFundScorecardDataURL(fund, rating) {
  const canvas = await buildScorecardCanvas(fund, rating)
  return canvas ? canvas.toDataURL('image/png') : null
}

/**
 * Render a branded 1080×1350 (Instagram-portrait) scorecard for one fund and
 * either open the native share sheet (mobile → IG/WhatsApp/Reddit) or download
 * the PNG. Returns 'shared' | 'downloaded' | 'cancelled' | false.
 */
export async function exportFundScorecardPNG(fund, rating, filename) {
  const model = fundScorecardModel(fund, rating)
  const canvas = await buildScorecardCanvas(fund, rating)
  if (!canvas) return false
  const fname = filename || `mfa_scorecard_${fund?.scheme_code || 'fund'}_${stamp()}.png`
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'))
  if (!blob) return false
  const shareText = model.hasScore
    ? `${model.name} scored ${model.scoreText}/10 (${model.verdict}) on Mutual Fund Assessor. Free, no login.`
    : `${model.name} on Mutual Fund Assessor. Free fund scoring, no login.`
  try {
    const file = new File([blob], fname, { type: 'image/png' })
    if (navigator.canShare && navigator.canShare({ files: [file] })) {
      await navigator.share({ files: [file], title: 'Mutual Fund Assessor', text: shareText })
      return 'shared'
    }
  } catch (e) {
    if (e && e.name === 'AbortError') return 'cancelled'
  }
  triggerDownload(blob, fname)
  return 'downloaded'
}
