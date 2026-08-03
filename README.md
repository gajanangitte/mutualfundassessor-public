# Mutual Fund Assessor

An open-source mutual fund portfolio analysis platform for Indian investors. It scores, analyzes, and compares mutual fund investments using quantitative models, market data, and portfolio analytics.

**Live**: [mutualfundassessor.web.app](https://mutualfundassessor.web.app)

**Source**: [github.com/gajanangitte/mutualfundassessor-public](https://github.com/gajanangitte/mutualfundassessor-public)

## ✨ Features

### For Beginners
- 📖 **Glossary** — 80+ financial terms explained in simple language with examples
- 🎯 **Guided Onboarding** — 4-step setup: Profile → Holdings → Analysis → Suggestions
- 💡 **Contextual Hints** — Tooltips and jargon tips throughout the app
- 🛡️ **Risk Tolerance Quiz** — Visual cards explaining Conservative/Moderate/Aggressive

### For Intermediate Investors
- 📊 **Portfolio Health Score** — 0-10 ML-based score with breakdown (returns, risk, cost, consistency, quality)
- 📈 **Fund Scoring** — Sigmoid-curve scoring relative to category peers
- 🔄 **Rebalancing Suggestions** — Priority-ranked actions (Increase/Decrease/Remove/Add)
- 🎯 **Goal Alignment** — Track progress toward Retirement, House, Education, Emergency goals
- 📉 **Drawdown Charts** — Underwater visualization of portfolio risk

### For Advanced Investors
- 🧠 **ML Analysis Pipeline** — 14 analysis modules + 9 ML models
- 📊 **Risk Metrics** — Sharpe, Sortino, Calmar, Omega, VaR, CVaR, Ulcer Index, Alpha, Beta
- 🔮 **Return Forecasting** — ARIMA + mean-reversion + sentiment-adjusted predictions
- 🌐 **Market Regime Detection** — Bull/Bear/Sideways/Recovery with regime-adjusted projections
- 🎲 **Monte Carlo Simulation** — 2000-path projections with SIP step-up modeling
- 📰 **News Sentiment** — Real-time market sentiment integrated into fund scoring
- 🔬 **Anomaly Detection** — MAD + CUSUM change-point detection
- 📊 **Correlation Matrix** — Pairwise fund correlation heatmap
- ⚡ **Stress Testing** — 7 historical crisis scenarios (2008 GFC, COVID, etc.)
- 🧬 **Portfolio Optimization** — Efficient frontier with Cholesky-regularized covariance
- 🏷️ **Behavioral Analysis** — Detects concentration bias, loss aversion, recency bias

## 🏗️ Architecture

```
Frontend (React + Vite + Tailwind)     Backend (FastAPI + Python)
Firebase Hosting                   →   ASGI-compatible hosting
├── Dashboard                          ├── /api/analysis/* (SSE streams)
├── Profile & Goals                    ├── /api/funds/* (search, top funds)
├── Portfolio Management               ├── /api/portfolio/* (CRUD)
├── Fund Explorer                      ├── /api/user/* (profile, goals)
├── Analysis (ML Pipeline)             ├── ML Services (14 modules)
├── Recommender                        ├── Data Sources (MFAPI, news)
├── Top Funds (22 categories)          └── PostgreSQL or SQLite
└── Glossary
```

## 🚀 Getting Started

### Prerequisites
- Node.js 18+
- Python 3.12+
- PostgreSQL for production; SQLite is supported for local development

### Frontend
```bash
cd frontend
npm install
cp .env.example .env  # Set VITE_API_URL
npm run dev
```

### Backend
```bash
cd backend
python -m venv venv
source venv/bin/activate  # or .\venv\Scripts\activate on Windows
pip install -r requirements.txt
cp .env.example .env  # Configure the database and optional integrations
uvicorn app.main:app --reload
```

### Running Tests
```bash
# Backend
cd backend
python -m pytest tests/ -q

# Frontend
cd frontend
npm test
npm run build
```

## 📊 ML Scoring Algorithm

Funds are scored 1-10 using sigmoid curves relative to category peers, then blended with category-specific overrides. The default weight profile (used when no category-specific profile applies) is:

| Weight Group | Weight | Metrics |
|---|---|---|
| Risk | 20% | Sharpe (40%), Sortino (35%), MaxDD (10%), VaR (10%), Volatility (5%) |
| Quality | 20% | AUM (log), Manager Tenure, CAGR compounding |
| Capture | 20% | Capture ratio (40%), Calmar (25%), Worst month (20%), Skewness (15%) |
| Value | 20% | Distance from 52-week high, contrarian signals |
| Returns | 10% | CAGR (25%), 1Y (35%), 3Y (40%) |
| Cost | 5% | Expense ratio (alpha-adjusted) |
| Consistency | 5% | Return consistency, positive-day ratio (both inverted: see code) |

Per-category profiles override these defaults significantly — e.g. ELSS sets Cost to 0% and Quality to 30%, Index sets Cost to 40%. See `_CATEGORY_WEIGHT_PROFILES` in `backend/app/services/ml/fund_scorer.py` for the full list.

The scorer also blends in a CAGR-anchored "long-term grounding" score per category (`_cagr_score = max(1.0, min(10.0, 1.5 + cagr * 0.40))`), then applies a soft cap (`_GROUP_SCORE_CAP = 9.0`) above which scores enter diminishing returns. Final adjustments: ±0.6 mean-reversion, ±0.3 market regime, ±0.2 news sentiment, ±0.5 LLM insight.

The Top Funds page uses a separate, simpler 6-bucket scorer in `backend/app/services/analysis/fund_scorer.py` (Returns / Risk-Adjusted / Downside / Cost / Concentration / Consistency) with category-aware weights — see `score_fund()` in that file.

## 🔒 Security

- Google OAuth + Guest ID authentication
- Rate limiting on all expensive endpoints
- Input validation and sanitization
- No raw error messages exposed
- Content-Length validation middleware
- defusedxml for XML parsing
- CORS restricted to frontend domain

## Contributing

Issues and pull requests are welcome. Never commit `.env` files, service-account credentials, databases, logs, browser captures, or production exports.

## License

[MIT](LICENSE)

## 🙏 Acknowledgments

- [MFAPI.in](https://mfapi.in) — Indian mutual fund NAV data
- [Recharts](https://recharts.org) — Charting library
- [Tailwind CSS](https://tailwindcss.com) — Styling
