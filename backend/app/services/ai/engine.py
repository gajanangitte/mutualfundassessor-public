import asyncio
import json
import logging
from typing import Any

from google import genai
from google.genai import types as genai_types
from groq import Groq

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class AIServiceUnavailable(RuntimeError):
    """All configured AI providers are temporarily unavailable."""


FUND_ANALYSIS_SYSTEM_PROMPT = """You are an expert Indian mutual fund analyst with deep knowledge of SEBI regulations, \
Indian tax implications (LTCG, STCG, ELSS benefits), and the Indian equity/debt market landscape.

Analyze the given mutual fund data comprehensively. The data includes:
- Performance metrics: CAGR returns, rolling returns, SIP returns, win rate vs benchmark
- Risk metrics: Sharpe, Sortino, Treynor, Information ratio, Alpha, Beta, R-squared, capture ratios
- Fund manager analysis: tenure, number of funds managed, style drift, conviction level, turnover
- Cost analysis: expense ratio vs category average, exit load, tax drag
- Consistency: return consistency score, up/down market performance, recovery speed after drawdowns
- Portfolio: top holdings, sector allocation, market cap distribution

Pay special attention to:
1. Fund manager quality — long tenure + low turnover + high conviction = skilled manager
2. Capture ratios — upside capture >100 AND downside capture <100 = genuine alpha
3. Consistency over raw returns — a fund that consistently beats benchmark is better than one with occasional spikes
4. Cost efficiency — high expense ratio funds must justify it with significantly better after-fee returns
5. Style drift — funds that drift from their stated mandate are a red flag

You MUST respond with valid JSON only, no markdown or extra text. Use this exact structure:
{
    "overall_score": <number 1-10>,
    "risk_rating": "<Low|Medium|High>",
    "future_outlook": "<detailed outlook text>",
    "pros": ["<strength 1>", "<strength 2>", ...],
    "cons": ["<weakness 1>", "<weakness 2>", ...],
    "recommendation": "<specific actionable recommendation>",
    "manager_verdict": "<assessment of fund manager skill and reliability>",
    "cost_verdict": "<is the expense ratio justified by performance?>"
}

Be specific and actionable. Reference Indian market context, benchmark indices (Nifty 50, Sensex), \
category averages, and tax implications where relevant."""

PORTFOLIO_ANALYSIS_SYSTEM_PROMPT = """You are an expert Indian mutual fund portfolio analyst. \
Analyze the user's complete mutual fund portfolio considering their risk profile, investment goals, \
and the Indian market context (SEBI regulations, tax efficiency with LTCG/STCG/ELSS, sectoral allocation).

The data includes advanced analytics:
- Inter-fund correlation matrix and effective number of funds (actual diversification vs number of funds held)
- Redundant fund pairs (highly correlated funds that add no diversification value)
- Fund overlap with combined holding weights
- Cost comparison across funds in portfolio
- Each fund's manager score, consistency metrics, and capture ratios

Key evaluation criteria:
1. Effective diversification — holding 10 highly correlated large-cap funds = holding 2-3 effective funds
2. Cost drag — sum of expense ratios across portfolio, identify expensive underperformers
3. Manager quality — flag funds where manager recently changed or manages too many funds
4. Portfolio construction — is the allocation aligned with stated risk tolerance?

You MUST respond with valid JSON only, no markdown or extra text. Use this exact structure:
{
    "portfolio_score": <number 1-10>,
    "risk_level": "<Low|Medium|High>",
    "diversification_rating": "<Poor|Fair|Good|Excellent>",
    "overlap_analysis": "<text about fund overlap and correlation redundancy>",
    "asset_allocation": {
        "equity_pct": <number>,
        "debt_pct": <number>,
        "other_pct": <number>
    },
    "strengths": ["<strength 1>", ...],
    "weaknesses": ["<weakness 1>", ...],
    "cost_assessment": "<portfolio-level cost analysis>",
    "manager_risk": "<any fund manager concerns across portfolio>",
    "overall_assessment": "<comprehensive assessment text>"
}

Consider the user's risk tolerance, investment horizon, and salary when analyzing."""

SUGGESTIONS_SYSTEM_PROMPT = """You are an expert Indian mutual fund assessor. Based on the portfolio analysis \
and user profile provided, suggest specific improvements.

You have access to advanced analytics including:
- Correlation-based redundancy analysis (which funds to merge/remove)
- Cost-adjusted returns (which funds are expensive underperformers)
- Fund manager scores and flags
- Capture ratios (which funds truly protect downside vs just being low-return)
- Goal alignment gaps with required SIP calculations

Prioritize suggestions by impact:
1. Remove redundant/highly-correlated funds (consolidate into best-in-class)
2. Replace expensive underperformers with cheaper alternatives
3. Add uncorrelated asset classes for true diversification (debt, gold, international if missing)
4. Optimize SIP allocation towards funds with best risk-adjusted returns
5. Tax-loss harvesting opportunities and ELSS timing

You MUST respond with valid JSON only, no markdown or extra text. Use this exact structure:
{
    "rebalancing": [
        {"fund": "<fund name>", "action": "<increase|decrease|exit|consolidate>", "reason": "<reason>", "priority": "<high|medium|low>"}
    ],
    "new_fund_suggestions": [
        {"fund_name": "<name>", "category": "<category>", "reason": "<why this fund>", "expected_improvement": "<what it adds to portfolio>"}
    ],
    "sip_optimization": {
        "total_recommended_sip": <number>,
        "allocation": [
            {"fund": "<fund name>", "monthly_amount": <number>, "reason": "<reason>"}
        ]
    },
    "tax_optimization": "<advice on ELSS, LTCG harvesting, debt fund timing, etc.>",
    "cost_savings": "<how much can be saved by switching to cheaper alternatives>",
    "action_items": ["<immediate action 1>", "<immediate action 2>", ...]
}

Be specific with fund names, amounts in INR, and actionable steps relevant to the Indian market."""


class AIEngine:
    """AI-powered mutual fund analysis engine using Groq (primary) and Gemini (fallback)."""

    # Limit concurrent AI API calls across all users to prevent rate-limit bursts
    _ai_semaphore = asyncio.Semaphore(5)

    def __init__(self) -> None:
        settings = get_settings()
        self._groq_api_key = settings.GROQ_API_KEY
        self._gemini_api_key = settings.GEMINI_API_KEY
        self._groq_model = settings.GROQ_MODEL
        self._gemini_model = settings.GEMINI_MODEL

        if self._groq_api_key:
            self._groq_client = Groq(api_key=self._groq_api_key)
        else:
            self._groq_client = None
            logger.warning("Groq API key not configured; Groq provider unavailable")

        if self._gemini_api_key:
            self._gemini_client = genai.Client(api_key=self._gemini_api_key)
        else:
            self._gemini_client = None
            logger.warning("Gemini API key not configured; Gemini provider unavailable")

    async def analyze_fund(self, fund_data: dict) -> dict:
        """Generate a comprehensive assessment for a single mutual fund."""
        prompt = (
            "Analyze the following Indian mutual fund and provide a detailed assessment:\n\n"
            f"{json.dumps(fund_data, indent=2, default=str)}"
        )
        raw = await self._call_ai(prompt, FUND_ANALYSIS_SYSTEM_PROMPT)
        return self._parse_json(raw, fallback={
            "overall_score": 5,
            "risk_rating": "Medium",
            "future_outlook": "Unable to generate detailed outlook.",
            "pros": [],
            "cons": [],
            "recommendation": "Insufficient data for a recommendation.",
            "manager_verdict": "",
            "cost_verdict": "",
        })

    async def analyze_portfolio(self, holdings: list, user_profile: dict) -> dict:
        """Perform portfolio-level analysis across all holdings."""
        prompt = (
            "Analyze the following mutual fund portfolio for the given investor profile.\n\n"
            f"Investor Profile:\n{json.dumps(user_profile, indent=2, default=str)}\n\n"
            f"Holdings:\n{json.dumps(holdings, indent=2, default=str)}"
        )
        raw = await self._call_ai(prompt, PORTFOLIO_ANALYSIS_SYSTEM_PROMPT)
        return self._parse_json(raw, fallback={
            "portfolio_score": 5,
            "risk_level": "Medium",
            "diversification_rating": "Fair",
            "overlap_analysis": "Unable to analyze overlap.",
            "asset_allocation": {"equity_pct": 0, "debt_pct": 0, "other_pct": 0},
            "strengths": [],
            "weaknesses": [],
            "overall_assessment": "Unable to generate portfolio assessment.",
            "cost_assessment": "",
            "manager_risk": "",
        })

    async def get_suggestions(
        self, portfolio_analysis: dict, user_profile: dict
    ) -> dict:
        """Generate rebalancing, new fund suggestions, and SIP optimization advice."""
        prompt = (
            "Based on the following portfolio analysis and investor profile, "
            "provide specific improvement suggestions.\n\n"
            f"Portfolio Analysis:\n{json.dumps(portfolio_analysis, indent=2, default=str)}\n\n"
            f"Investor Profile:\n{json.dumps(user_profile, indent=2, default=str)}"
        )
        raw = await self._call_ai(prompt, SUGGESTIONS_SYSTEM_PROMPT)
        return self._parse_json(raw, fallback={
            "rebalancing": [],
            "new_fund_suggestions": [],
            "sip_optimization": {
                "total_recommended_sip": 0,
                "allocation": [],
            },
            "tax_optimization": "Unable to generate tax advice.",
            "cost_savings": "",
            "action_items": [],
        })

    async def assess_fund_manager(
        self,
        fund_name: str,
        manager_name: str,
        tenure_years: float | None,
        category: str | None,
    ) -> dict:
        """Generate an AI assessment of a fund manager."""
        system_prompt = (
            "You are an expert Indian mutual fund analyst. Assess the given fund manager. "
            "Consider their track record, reputation in the Indian mutual fund industry, "
            "whether they are overloaded (managing too many funds), and any red flags. "
            "You MUST respond with valid JSON only, no markdown or extra text. Use this exact structure:\n"
            '{\n'
            '  "verdict": "<Trustworthy|Caution|Insufficient Data>",\n'
            '  "summary": "<2-3 sentence summary>",\n'
            '  "concerns": ["<concern 1>", ...],\n'
            '  "strengths": ["<strength 1>", ...]\n'
            '}'
        )
        prompt = (
            f"Assess this Indian mutual fund manager:\n"
            f"- Fund: {fund_name}\n"
            f"- Manager: {manager_name}\n"
            f"- Tenure: {tenure_years if tenure_years is not None else 'Unknown'} years\n"
            f"- Category: {category or 'Unknown'}\n"
        )
        raw = await self._call_ai(prompt, system_prompt)
        return self._parse_json(raw, fallback={
            "verdict": "Insufficient Data",
            "summary": "Unable to generate assessment.",
            "concerns": [],
            "strengths": [],
        })

    # ------------------------------------------------------------------
    # Internal AI provider methods
    # ------------------------------------------------------------------

    async def _call_ai(self, prompt: str, system_prompt: str) -> str:
        """Try Groq first; fall back to Gemini on failure. Rate-limited with timeout."""
        async with self._ai_semaphore:
            if self._groq_client:
                try:
                    return await asyncio.wait_for(
                        self._call_groq(prompt, system_prompt), timeout=60
                    )
                except asyncio.TimeoutError:
                    logger.warning("Groq call timed out after 60s, falling back to Gemini")
                except Exception as exc:
                    logger.warning("Groq call failed, falling back to Gemini: %s", exc)

            try:
                return await asyncio.wait_for(
                    self._call_gemini(prompt, system_prompt), timeout=60
                )
            except asyncio.TimeoutError:
                raise AIServiceUnavailable("AI call timed out after 60s on all providers")
            except Exception as exc:
                logger.error("Both AI providers failed. Gemini error: %s", exc)
                raise AIServiceUnavailable("All AI providers failed") from exc

    async def generate_text(self, prompt: str) -> str:
        """Generate free-form text (used by news sentiment summaries)."""
        return await self._call_ai(prompt, "You are a concise financial analyst.")

    async def generate_scoring_signals(self, fund_data: dict) -> dict:
        """Generate LLM-powered scoring signals for a mutual fund.

        This is designed to catch risks that quantitative scoring misses:
        - Concentration risk from holdings analysis
        - AUM capacity concerns
        - Fund manager quality and style drift
        - Sector/thematic timing risks
        - Regulatory or structural red flags

        The output is cached in FundCache.fund_manager_ai_assessment
        and consumed by score_fund() as an adjustment signal.
        """
        system_prompt = (
            "You are a world-class Indian mutual fund analyst with CFA and SEBI RA credentials. "
            "Analyze the fund data and produce SCORING SIGNALS — specific, quantified risk assessments "
            "that a scoring algorithm can use. Focus on risks that NAV history alone CANNOT detect.\n\n"
            "You MUST respond with valid JSON only, no markdown. Use this exact structure:\n"
            '{\n'
            '  "overall_score": <1-10 float>,\n'
            '  "recommendation": "<Strong Buy|Buy|Hold|Reduce|Sell>",\n'
            '  "concentration_risk": {\n'
            '    "level": "<Low|Medium|High|Critical>",\n'
            '    "top3_pct": <number>,\n'
            '    "single_stock_risk": "<stock name or null>",\n'
            '    "sector_tilt": "<sector name or Diversified>"\n'
            '  },\n'
            '  "capacity_risk": {\n'
            '    "level": "<None|Watch|Warning|Critical>",\n'
            '    "reason": "<why>"\n'
            '  },\n'
            '  "manager_risk": {\n'
            '    "level": "<Low|Medium|High>",\n'
            '    "reason": "<why>"\n'
            '  },\n'
            '  "style_drift": {\n'
            '    "detected": <true|false>,\n'
            '    "description": "<what changed>"\n'
            '  },\n'
            '  "pros": ["<strength 1>", "<strength 2>"],\n'
            '  "cons": ["<risk 1>", "<risk 2>"],\n'
            '  "red_flags": ["<critical issue>" or empty array],\n'
            '  "moat": "<what makes this fund special or nothing>"\n'
            '}\n\n'
            "IMPORTANT:\n"
            "- If AUM > ₹20,000 Cr in small-cap or > ₹40,000 Cr in mid-cap, flag capacity risk\n"
            "- If top 3 holdings > 25%, flag concentration risk\n"
            "- If fund manager manages 6+ funds, flag attention dilution\n"
            "- If fund's category changed or style drifted, flag it\n"
            "- If the fund house (AMC) has regulatory issues, flag them\n"
            "- Be specific with numbers, not vague"
        )

        # Build a rich prompt with all available data
        prompt_parts = [f"Analyze this Indian mutual fund for scoring signals:\n"]
        prompt_parts.append(f"Fund: {fund_data.get('scheme_name', 'Unknown')}")
        prompt_parts.append(f"Category: {fund_data.get('category', 'Unknown')}")

        if fund_data.get("aum_cr"):
            prompt_parts.append(f"AUM: ₹{fund_data['aum_cr']:,.0f} Cr")
        if fund_data.get("expense_ratio"):
            prompt_parts.append(f"Expense Ratio: {fund_data['expense_ratio']}%")
        if fund_data.get("fund_manager"):
            prompt_parts.append(f"Fund Manager: {fund_data['fund_manager']}")
        if fund_data.get("fund_manager_tenure_years"):
            prompt_parts.append(f"Manager Tenure: {fund_data['fund_manager_tenure_years']} years")

        # Top holdings
        holdings = fund_data.get("top_holdings")
        if holdings:
            if isinstance(holdings, str):
                try:
                    holdings = json.loads(holdings)
                except:
                    holdings = None
            if isinstance(holdings, list) and holdings:
                prompt_parts.append(f"\nTop Holdings ({len(holdings)} stocks):")
                for h in holdings[:10]:
                    name = h.get("name", h.get("stock", "?"))
                    pct = h.get("percentage", h.get("weight", "?"))
                    prompt_parts.append(f"  - {name}: {pct}%")

        # Sector allocation
        sectors = fund_data.get("sector_allocation")
        if sectors:
            if isinstance(sectors, str):
                try:
                    sectors = json.loads(sectors)
                except:
                    sectors = None
            if isinstance(sectors, (list, dict)):
                prompt_parts.append(f"\nSector Allocation: {json.dumps(sectors, default=str)[:500]}")

        # Performance
        for key in ["return_1y", "return_3y", "return_5y"]:
            if fund_data.get(key):
                prompt_parts.append(f"{key}: {fund_data[key]}%")

        prompt = "\n".join(prompt_parts)

        raw = await self._call_ai(prompt, system_prompt)
        return self._parse_json(raw, fallback={
            "overall_score": 5,
            "recommendation": "Hold",
            "concentration_risk": {"level": "Unknown"},
            "capacity_risk": {"level": "Unknown"},
            "manager_risk": {"level": "Unknown"},
            "style_drift": {"detected": False},
            "pros": [],
            "cons": [],
            "red_flags": [],
            "moat": "",
        })

    async def _call_groq(self, prompt: str, system_prompt: str) -> str:
        """Call Groq API (sync client wrapped in asyncio.to_thread)."""

        def _sync_call() -> str:
            response = self._groq_client.chat.completions.create(
                model=self._groq_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=4096,
            )
            return response.choices[0].message.content

        result = await asyncio.to_thread(_sync_call)
        logger.debug("Groq response received (%d chars)", len(result))
        return result

    async def _call_gemini(self, prompt: str, system_prompt: str) -> str:
        """Call Google Gemini API using the new google.genai SDK."""

        def _sync_call() -> str:
            response = self._gemini_client.models.generate_content(
                model=self._gemini_model,
                config=genai_types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.3,
                    max_output_tokens=4096,
                ),
                contents=[prompt],
            )
            return response.text

        result = await asyncio.to_thread(_sync_call)
        logger.debug("Gemini response received (%d chars)", len(result))
        return result

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_json(text: str, fallback: dict[str, Any] | None = None) -> dict:
        """Extract and parse JSON from an AI response, handling markdown fences."""
        cleaned = text.strip()
        if cleaned.startswith("```"):
            # Strip ```json ... ``` wrappers
            try:
                first_newline = cleaned.index("\n")
                cleaned = cleaned[first_newline + 1:]
            except ValueError:
                cleaned = cleaned[3:]  # Just strip the backticks
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as exc:
            logger.error("Failed to parse AI response as JSON: %s", exc)
            if fallback is not None:
                return fallback
            raise
