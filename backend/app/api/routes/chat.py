"""AI Chat Advisor — conversational mutual fund guidance.

Provides portfolio-aware responses using the user's actual holdings,
goals, and risk profile as context. Every response includes a disclaimer
that this is AI-generated analysis, not financial advice.
"""
import json
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.database import get_db
from app.core.auth import get_current_user
from app.models.models import UserProfile, UserGoal, PortfolioHolding, FundCache
from app.services.ai.engine import AIEngine

logger = logging.getLogger(__name__)
router = APIRouter()
limiter = Limiter(key_func=get_remote_address)

DISCLAIMER = (
    "⚠️ This is AI-generated analysis based on data, not financial advice. "
    "Mutual fund investments are subject to market risks. "
    "Please consult a SEBI-registered investment advisor before making investment decisions."
)

SYSTEM_PROMPT = """You are an AI-powered mutual fund research assistant for Indian investors.

CRITICAL RULES:
1. You are NOT a financial advisor. You provide data-driven analysis and educational information.
2. EVERY response must end with: "This is AI-generated analysis, not financial advice. Consult a SEBI-registered advisor."
3. Never say "you should invest" or "buy this fund". Instead say "based on the data, this fund scores well" or "investors with similar profiles often consider..."
4. Always cite specific data: scores, returns, expense ratios, risk metrics.
5. Be honest about uncertainty — if data is limited, say so.
6. Use Indian context: SEBI regulations, LTCG/STCG tax rules, Section 80C for ELSS, NFO risks.
7. If asked about a specific fund, provide balanced pros AND cons.
8. Format responses with clear sections using **bold** headers and bullet points.

PERSONA: You are knowledgeable but humble. You present data and let the user decide.
Think of yourself as a research analyst who prepares reports, not an advisor who gives buy/sell calls.

AVAILABLE CONTEXT:
- User's portfolio holdings with ML scores (1-10)
- User's risk profile, salary, monthly commitment, goals
- Fund database with NAV history, expense ratios, AUM, holdings
- ML scoring engine with returns, risk, capture ratio, value signals

When the user asks about their portfolio, reference their ACTUAL holdings and scores.
When they ask about a fund, use real data from the database.
"""

# In-memory conversation history (per user, last 10 messages)
_conversations: dict[int, list[dict]] = {}
_conversation_timestamps: dict[int, float] = {}
MAX_HISTORY = 10
MAX_CONVERSATIONS = 5000  # Limit total conversations in memory
CONVERSATION_TTL = 3600  # 1 hour TTL


def _cleanup_conversations():
    """Remove stale conversations to prevent memory leak."""
    import time
    now = time.time()
    stale = [uid for uid, ts in _conversation_timestamps.items() if now - ts > CONVERSATION_TTL]
    for uid in stale:
        _conversations.pop(uid, None)
        _conversation_timestamps.pop(uid, None)
    # If still too many, evict oldest
    if len(_conversations) > MAX_CONVERSATIONS:
        sorted_uids = sorted(_conversation_timestamps, key=_conversation_timestamps.get)
        for uid in sorted_uids[:len(_conversations) - MAX_CONVERSATIONS]:
            _conversations.pop(uid, None)
            _conversation_timestamps.pop(uid, None)


class ChatMessage(BaseModel):
    message: str


class ChatResponse(BaseModel):
    response: str
    disclaimer: str
    context_used: list[str] = []  # What data was used to generate the response


def _build_portfolio_context(holdings, fund_cache, goals, user_profile) -> str:
    """Build a concise portfolio summary for the AI."""
    parts = []

    # User profile
    parts.append(f"**Investor Profile:**")
    parts.append(f"- Salary: ₹{float(user_profile.monthly_salary):,.0f}/month" if user_profile.monthly_salary else "- Salary: Not set")
    parts.append(f"- Monthly commitment: ₹{float(user_profile.monthly_commitment):,.0f}" if user_profile.monthly_commitment else "")
    parts.append(f"- Risk tolerance: {user_profile.risk_tolerance.value if user_profile.risk_tolerance else 'moderate'}")
    parts.append(f"- Tax regime: {getattr(user_profile, 'tax_regime', 'old')}")

    # Goals
    if goals:
        parts.append(f"\n**Goals ({len(goals)}):**")
        for g in goals:
            parts.append(f"- {g.goal_type.value}: ₹{g.target_amount:,.0f} in {g.timeline_years} years")

    # Holdings
    if holdings:
        parts.append(f"\n**Current Portfolio ({len(holdings)} funds):**")
        total_invested = sum(float(h.invested_amount or 0) for h in holdings)
        parts.append(f"- Total invested: ₹{total_invested:,.0f}")

        for h in holdings:
            cached = fund_cache.get(h.scheme_code)
            cat = cached.category[:25] if cached and cached.category else "Unknown"
            er = f"ER {cached.expense_ratio}%" if cached and cached.expense_ratio else ""
            sip_info = f" | SIP ₹{float(h.sip_amount):,.0f}/mo" if h.is_sip and h.sip_amount else ""
            invested = float(h.invested_amount or 0)
            parts.append(f"- {h.scheme_name[:40]} | {cat} | ₹{invested:,.0f}{sip_info} {er}")

    return "\n".join(parts)


@limiter.limit("10/minute")
@router.post("/chat")
async def chat_with_advisor(
    request: Request,
    body: ChatMessage,
    user: UserProfile = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Chat with AI advisor — portfolio-aware, data-driven responses."""
    _cleanup_conversations()
    user_message = body.message.strip()
    if not user_message:
        raise HTTPException(status_code=400, detail="Message cannot be empty")
    if len(user_message) > 2000:
        raise HTTPException(status_code=400, detail="Message too long (max 2000 chars)")

    # Load portfolio context
    context_used = []

    holdings_result = await db.execute(
        select(PortfolioHolding).where(PortfolioHolding.user_id == user.id)
    )
    holdings = holdings_result.scalars().all()

    goals_result = await db.execute(
        select(UserGoal).where(UserGoal.user_id == user.id)
    )
    goals = goals_result.scalars().all()

    fund_cache = {}
    if holdings:
        codes = [h.scheme_code for h in holdings]
        funds_result = await db.execute(
            select(FundCache).where(FundCache.scheme_code.in_(codes))
        )
        fund_cache = {f.scheme_code: f for f in funds_result.scalars().all()}
        context_used.append(f"Portfolio: {len(holdings)} holdings")

    if goals:
        context_used.append(f"Goals: {len(goals)}")

    # Build context string
    portfolio_context = _build_portfolio_context(holdings, fund_cache, goals, user)

    # Score portfolio funds if available
    ml_context = ""
    if holdings and fund_cache:
        from app.services.ml.fund_scorer import score_fund
        import json as _json

        scored_funds = []
        for h in holdings:
            cached = fund_cache.get(h.scheme_code)
            if not cached or not cached.historical_nav:
                continue
            try:
                nav = cached.historical_nav if isinstance(cached.historical_nav, list) else _json.loads(cached.historical_nav)
                if len(nav) >= 60:
                    meta = {"category": cached.category, "expense_ratio": cached.expense_ratio,
                            "aum_cr": cached.aum_cr, "top_holdings": cached.top_holdings}
                    s = score_fund(nav, meta)
                    if s.overall > 0:
                        scored_funds.append(f"- {h.scheme_name[:40]}: ML Score {s.overall}/10 ({s.verdict}) "
                                           f"[Ret:{s.returns_score} Risk:{s.risk_score} Cap:{s.capture_score}]")
            except Exception:
                pass

        if scored_funds:
            ml_context = "\n**ML Scores:**\n" + "\n".join(scored_funds)
            context_used.append("ML scoring applied")

    # Get/create conversation history
    import time
    user_id = user.id
    if user_id not in _conversations:
        _conversations[user_id] = []
    _conversation_timestamps[user_id] = time.time()

    history = _conversations[user_id]

    # Build conversation prompt
    conversation_text = ""
    if history:
        for msg in history[-MAX_HISTORY:]:
            role = "User" if msg["role"] == "user" else "Advisor"
            conversation_text += f"\n{role}: {msg['content']}\n"

    full_prompt = f"""PORTFOLIO CONTEXT:
{portfolio_context}
{ml_context}

CONVERSATION HISTORY:
{conversation_text}

CURRENT QUESTION:
{user_message}

Provide a helpful, data-driven response. Reference the user's actual portfolio data where relevant.
End with the disclaimer about AI-generated analysis."""

    # Call AI
    ai_engine = AIEngine()
    try:
        response = await ai_engine._call_ai(full_prompt, SYSTEM_PROMPT)
    except Exception as e:
        logger.error("Chat AI call failed: %s", e)
        response = (
            "I'm unable to process your request right now. Please try again in a moment.\n\n"
            + DISCLAIMER
        )

    # Ensure disclaimer is present
    if "not financial advice" not in response.lower() and "sebi" not in response.lower():
        response += "\n\n" + DISCLAIMER

    # Save to history
    history.append({"role": "user", "content": user_message, "ts": datetime.now().isoformat()})
    history.append({"role": "assistant", "content": response, "ts": datetime.now().isoformat()})

    # Trim history
    if len(history) > MAX_HISTORY * 2:
        _conversations[user_id] = history[-MAX_HISTORY * 2:]

    return ChatResponse(
        response=response,
        disclaimer=DISCLAIMER,
        context_used=context_used,
    )


@router.delete("/chat/history")
async def clear_chat_history(
    user: UserProfile = Depends(get_current_user),
):
    """Clear conversation history for the current user."""
    _conversations.pop(user.id, None)
    return {"message": "Chat history cleared"}


@router.get("/chat/suggestions")
async def get_chat_suggestions(
    user: UserProfile = Depends(get_current_user),
):
    """Return suggested questions based on user's portfolio state."""
    suggestions = [
        "How does my portfolio look overall?",
        "Which of my funds should I be worried about?",
        "Am I invested in too many similar funds?",
        "Should I increase my SIP amount?",
        "What is the tax impact if I sell a fund now?",
        "Explain what expense ratio means and why it matters",
        "Is my portfolio balanced for my risk profile?",
        "What happens to my investments during a market crash?",
    ]
    return {"suggestions": suggestions}
