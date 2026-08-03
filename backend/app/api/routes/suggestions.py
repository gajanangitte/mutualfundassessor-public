from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.database import get_db
from app.core.auth import get_current_user
from app.models.models import AnalysisHistory, UserProfile

router = APIRouter()


@router.get("/")
async def get_latest_suggestions(
    db: AsyncSession = Depends(get_db),
    user: UserProfile = Depends(get_current_user),
):
    """Get the most recent AI suggestions for the authenticated user."""
    result = await db.execute(
        select(AnalysisHistory)
        .where(
            AnalysisHistory.analysis_type == "suggestions",
            AnalysisHistory.user_id == user.id,
        )
        .order_by(AnalysisHistory.created_at.desc())
        .limit(1)
    )
    history = result.scalar_one_or_none()
    if history:
        return history.result
    return {"status": "no_suggestions", "message": "Run analysis first to get suggestions."}
