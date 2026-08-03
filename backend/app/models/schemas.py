import re

from pydantic import BaseModel, Field, field_validator
from typing import Optional
from datetime import datetime
from enum import Enum

from app.services.analysis.fund_scorer import RECOMMENDATION_DISCLAIMER


class RiskToleranceEnum(str, Enum):
    conservative = "conservative"
    moderate = "moderate"
    aggressive = "aggressive"


class GoalTypeEnum(str, Enum):
    retirement = "retirement"
    house_purchase = "house_purchase"
    children_education = "children_education"
    emergency_fund = "emergency_fund"
    wealth_building = "wealth_building"
    tax_saving = "tax_saving"


# --- User Profile ---

def _sanitize_string(v: str) -> str:
    """Strip HTML tags and control characters to prevent XSS."""
    v = re.sub(r'<[^>]+>', '', v)
    v = re.sub(r'[\x00-\x1f\x7f]', '', v)
    return v.strip()


class GoalCreate(BaseModel):
    goal_type: GoalTypeEnum
    target_amount: float = Field(gt=0, description="Target amount in INR")
    timeline_years: int = Field(gt=0, le=50, description="Timeline to achieve the goal in years")
    description: Optional[str] = Field(None, max_length=500)

    @field_validator('description')
    @classmethod
    def sanitize_description(cls, v):
        if v is None:
            return v
        return _sanitize_string(v)


class GoalResponse(GoalCreate):
    id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class UserProfileCreate(BaseModel):
    monthly_salary: float = Field(ge=0, description="Monthly in-hand salary in INR")
    monthly_commitment: float = Field(ge=0, description="Monthly SIP commitment in INR")
    risk_tolerance: RiskToleranceEnum = RiskToleranceEnum.moderate
    tax_regime: str = Field("new", description="Income tax regime: 'old' (with deductions) or 'new' (lower rates, no deductions)")


class UserProfileUpdate(BaseModel):
    monthly_salary: Optional[float] = Field(None, ge=0)
    monthly_commitment: Optional[float] = Field(None, ge=0)
    risk_tolerance: Optional[RiskToleranceEnum] = None
    tax_regime: Optional[str] = None


class UserProfileResponse(BaseModel):
    id: int
    firebase_uid: Optional[str] = None
    display_name: Optional[str] = None
    email: Optional[str] = None
    photo_url: Optional[str] = None
    monthly_salary: float
    monthly_commitment: float
    risk_tolerance: RiskToleranceEnum
    tax_regime: Optional[str] = "new"
    goals: list[GoalResponse] = []
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# --- Portfolio ---

class HoldingCreate(BaseModel):
    scheme_code: str = Field(description="AMFI scheme code")
    scheme_name: str = Field(max_length=200)

    @field_validator('scheme_name')
    @classmethod
    def sanitize_name(cls, v):
        return _sanitize_string(v)
    units: float = Field(gt=0)
    purchase_date: Optional[datetime] = None
    purchase_nav: Optional[float] = None
    invested_amount: float = Field(gt=0)
    current_value: Optional[float] = None
    is_sip: bool = False
    sip_amount: Optional[float] = None
    sip_day: Optional[int] = None
    sip_end_date: Optional[datetime] = None


class HoldingUpdate(BaseModel):
    units: Optional[float] = Field(None, gt=0)
    invested_amount: Optional[float] = Field(None, gt=0)
    current_value: Optional[float] = None
    is_sip: Optional[bool] = None
    sip_amount: Optional[float] = None


class HoldingResponse(BaseModel):
    id: int
    scheme_code: str
    scheme_name: str
    units: float
    purchase_date: Optional[datetime] = None
    purchase_nav: Optional[float] = None
    invested_amount: float
    is_sip: bool
    sip_amount: Optional[float]
    sip_day: Optional[int] = None
    sip_active: Optional[bool] = True
    sip_start_date: Optional[datetime] = None
    sip_end_date: Optional[datetime] = None
    current_nav: Optional[float] = None
    current_value: Optional[float] = None
    gain_loss: Optional[float] = None
    gain_loss_pct: Optional[float] = None
    xirr: Optional[float] = None
    nav_stale: Optional[bool] = None
    nav_age_days: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Fund ---

class FundSearchResult(BaseModel):
    scheme_code: str
    scheme_name: str
    amc: Optional[str] = None
    category: Optional[str] = None
    latest_nav: Optional[float] = None
    nav_date: Optional[datetime] = None
    return_1y: Optional[float] = None
    return_3y: Optional[float] = None
    return_5y: Optional[float] = None
    rating_value_research: Optional[int] = None
    expense_ratio: Optional[float] = None

    model_config = {"from_attributes": True}


class FundDetailResponse(BaseModel):
    scheme_code: str
    scheme_name: str
    amc: Optional[str] = None
    category: Optional[str] = None
    sub_category: Optional[str] = None
    scheme_type: Optional[str] = None
    latest_nav: Optional[float] = None
    nav_date: Optional[datetime] = None

    return_1y: Optional[float] = None
    return_3y: Optional[float] = None
    return_5y: Optional[float] = None
    return_10y: Optional[float] = None

    expense_ratio: Optional[float] = None
    aum_cr: Optional[float] = None
    sharpe_ratio: Optional[float] = None
    sortino_ratio: Optional[float] = None
    std_deviation: Optional[float] = None
    beta: Optional[float] = None
    alpha: Optional[float] = None
    max_drawdown: Optional[float] = None

    # Advanced risk metrics
    treynor_ratio: Optional[float] = None
    information_ratio: Optional[float] = None
    r_squared: Optional[float] = None
    upside_capture: Optional[float] = None
    downside_capture: Optional[float] = None
    tracking_error: Optional[float] = None

    fund_manager: Optional[str] = None
    fund_manager_tenure_years: Optional[float] = None
    fund_manager_num_funds: Optional[int] = None
    fund_manager_change_count: Optional[int] = None
    portfolio_turnover: Optional[float] = None
    exit_load: Optional[str] = None
    lock_in_period: Optional[str] = None

    # Cost & efficiency
    expense_ratio_category_avg: Optional[float] = None
    style_drift_score: Optional[float] = None
    consistency_metrics: Optional[dict] = None

    rating_value_research: Optional[int] = None
    rating_moneycontrol: Optional[float] = None
    risk_grade: Optional[str] = None
    risk_label: Optional[str] = None  # SEBI Risk-o-meter
    return_grade: Optional[str] = None

    top_holdings: Optional[list[dict]] = None
    sector_allocation: Optional[list[dict]] = None
    market_cap_allocation: Optional[dict] = None

    last_refreshed: Optional[datetime] = None

    model_config = {"from_attributes": True}


# --- Analysis ---

class FundAssessmentResponse(BaseModel):
    scheme_code: str
    scheme_name: str
    overall_score: float = Field(description="1-10 rating")
    risk_rating: str
    future_outlook: str
    pros: list[str]
    cons: list[str]
    recommendation: str
    detailed_analysis: dict
    manager_verdict: Optional[str] = None
    cost_verdict: Optional[str] = None


class PortfolioAnalysisResponse(BaseModel):
    diversification_score: float
    overlap_warnings: list[dict] = []
    sector_concentration: dict = {}
    market_cap_distribution: dict = {}
    risk_return_profile: list[dict] = []
    goal_alignment: list[dict] = []
    fund_assessments: list[FundAssessmentResponse] = []
    correlation_analysis: Optional[dict] = None
    effective_funds: Optional[dict] = None
    redundant_funds: Optional[list[dict]] = None
    cost_assessment: Optional[str] = None
    manager_risk: Optional[str] = None
    warnings: list[str] = []


class SuggestionResponse(BaseModel):
    rebalancing: list[dict]
    new_fund_suggestions: list[dict]
    sip_optimization: list[dict]
    sip_context: Optional[dict] = None
    top_picks: Optional[dict] = None
    goal_progress: list[dict]
    summary: str
    summary_data: Optional[dict] = None
    detailed_rationale: str
    cost_savings: Optional[str] = None
    behavioral_insights: Optional[dict] = None
    tax_insights: Optional[dict] = None
    disclaimer: str = RECOMMENDATION_DISCLAIMER


# --- Fund Rating (computed score) ---

class MetricRating(BaseModel):
    value: Optional[float | str] = None
    verdict: str
    color: str
    score: Optional[float] = None


class FundRatingResponse(BaseModel):
    overall_score: float = Field(description="Computed score 1-10")
    verdict: str = Field(description="Poor / Below Average / Average / Good / Excellent")
    metrics: dict[str, MetricRating]


# --- Fund Manager AI Assessment ---

class FundManagerAssessmentResponse(BaseModel):
    verdict: str = Field(description="Trustworthy / Caution / Insufficient Data")
    summary: str
    concerns: list[str] = []
    strengths: list[str] = []
    cached: bool = False
