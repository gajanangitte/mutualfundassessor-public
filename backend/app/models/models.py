import enum
from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Float, Text, DateTime, Enum, JSON, ForeignKey, Boolean, Date,
    CheckConstraint, Index, UniqueConstraint, text
)
from sqlalchemy.orm import relationship
from app.core.database import Base


class RiskTolerance(str, enum.Enum):
    CONSERVATIVE = "conservative"
    MODERATE = "moderate"
    AGGRESSIVE = "aggressive"


class GoalType(str, enum.Enum):
    RETIREMENT = "retirement"
    HOUSE_PURCHASE = "house_purchase"
    CHILDREN_EDUCATION = "children_education"
    EMERGENCY_FUND = "emergency_fund"
    WEALTH_BUILDING = "wealth_building"
    TAX_SAVING = "tax_saving"


class UserProfile(Base):
    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint('monthly_salary >= 0', name='ck_user_salary_non_negative'),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    firebase_uid = Column(String(255), unique=True, nullable=True, index=True)
    display_name = Column(String(255), nullable=True)
    email = Column(String(255), nullable=True)
    photo_url = Column(String(500), nullable=True)
    monthly_salary = Column(Float, nullable=False, default=0)
    monthly_commitment = Column(Float, nullable=False, default=0)
    risk_tolerance = Column(Enum(RiskTolerance), nullable=False, default=RiskTolerance.MODERATE)
    tax_regime = Column(String(10), nullable=True, default="new")  # "old" or "new"
    weekly_digest_enabled = Column(Boolean, nullable=False, default=False)
    nav_alerts_enabled = Column(Boolean, nullable=False, default=True)
    last_digest_sent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    goals = relationship("UserGoal", back_populates="user", cascade="all, delete-orphan")
    holdings = relationship("PortfolioHolding", back_populates="user", cascade="all, delete-orphan")


class UserGoal(Base):
    __tablename__ = "user_goals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False)
    goal_type = Column(Enum(GoalType), nullable=False)
    target_amount = Column(Float, nullable=False)
    timeline_years = Column(Integer, nullable=False)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("UserProfile", back_populates="goals")


class PortfolioHolding(Base):
    __tablename__ = "portfolio_holdings"
    __table_args__ = (
        UniqueConstraint('user_id', 'scheme_code', name='uq_user_scheme'),
        CheckConstraint('units > 0', name='ck_holding_units_positive'),
        CheckConstraint('purchase_nav >= 0', name='ck_holding_purchase_nav_non_negative'),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    scheme_code = Column(String(20), nullable=False)
    scheme_name = Column(String(500), nullable=False)
    units = Column(Float, nullable=False)
    purchase_date = Column(DateTime, nullable=True)
    purchase_nav = Column(Float, nullable=True)
    invested_amount = Column(Float, nullable=False)
    current_value = Column(Float, nullable=True)
    is_sip = Column(Boolean, default=False)
    sip_amount = Column(Float, nullable=True)
    sip_day = Column(Integer, nullable=True)       # Day of month (1-28) when SIP runs
    sip_active = Column(Boolean, default=True)      # False = SIP paused/stopped
    sip_start_date = Column(DateTime, nullable=True)
    sip_end_date = Column(DateTime, nullable=True)  # User-set stop date
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("UserProfile", back_populates="holdings")
    transactions = relationship("Transaction", back_populates="holding", cascade="all, delete-orphan")


class FundCache(Base):
    __tablename__ = "fund_cache"

    id = Column(Integer, primary_key=True, autoincrement=True)
    scheme_code = Column(String(20), unique=True, nullable=False, index=True)
    scheme_name = Column(String(500), nullable=False)
    amc = Column(Text, nullable=True)
    category = Column(String(100), nullable=True, index=True)
    sub_category = Column(String(100), nullable=True)
    scheme_type = Column(String(50), nullable=True)

    # NAV data
    latest_nav = Column(Float, nullable=True)
    nav_date = Column(DateTime, nullable=True)

    # Returns
    return_1y = Column(Float, nullable=True)
    return_3y = Column(Float, nullable=True)
    return_5y = Column(Float, nullable=True)
    return_10y = Column(Float, nullable=True)

    # Risk metrics
    expense_ratio = Column(Float, nullable=True)
    aum_cr = Column(Float, nullable=True)  # AUM in crores
    sharpe_ratio = Column(Float, nullable=True)
    sortino_ratio = Column(Float, nullable=True)
    std_deviation = Column(Float, nullable=True)
    beta = Column(Float, nullable=True)
    alpha = Column(Float, nullable=True)
    max_drawdown = Column(Float, nullable=True)

    # Advanced risk metrics
    treynor_ratio = Column(Float, nullable=True)
    information_ratio = Column(Float, nullable=True)
    r_squared = Column(Float, nullable=True)
    upside_capture = Column(Float, nullable=True)
    downside_capture = Column(Float, nullable=True)
    tracking_error = Column(Float, nullable=True)

    # Fund quality
    fund_manager = Column(Text, nullable=True)
    fund_manager_tenure_years = Column(Float, nullable=True)
    fund_manager_num_funds = Column(Integer, nullable=True)
    fund_manager_change_count = Column(Integer, nullable=True)
    portfolio_turnover = Column(Float, nullable=True)
    exit_load = Column(Text, nullable=True)
    lock_in_period = Column(String(100), nullable=True)

    # Cost & efficiency
    expense_ratio_category_avg = Column(Float, nullable=True)
    style_drift_score = Column(Float, nullable=True)  # 0-1, how much style has changed

    # Consistency metrics (stored as JSON)
    consistency_metrics = Column(JSON, nullable=True)  # {win_rate, up_capture, down_capture, recovery_days_avg}

    # Ratings
    rating_value_research = Column(Integer, nullable=True)  # 1-5 stars
    rating_moneycontrol = Column(Float, nullable=True)
    risk_grade = Column(String(50), nullable=True)
    risk_label = Column(String(50), nullable=True)  # SEBI Risk-o-meter: Low, Low to Moderate, Moderate, Moderately High, High, Very High
    return_grade = Column(String(50), nullable=True)

    # Portfolio composition (stored as JSON)
    top_holdings = Column(JSON, nullable=True)  # [{name, percentage}]
    sector_allocation = Column(JSON, nullable=True)  # [{sector, percentage}]
    market_cap_allocation = Column(JSON, nullable=True)  # {large_cap, mid_cap, small_cap}

    # Historical NAV (stored as JSON list of {date, nav})
    historical_nav = Column(JSON, nullable=True)

    # AI assessments (cached)
    fund_manager_ai_assessment = Column(JSON, nullable=True)
    fund_manager_ai_assessment_at = Column(DateTime, nullable=True)

    # Metadata
    last_refreshed = Column(DateTime, default=datetime.utcnow)
    data_sources = Column(JSON, nullable=True)
    metadata_attempted_at = Column(DateTime, nullable=True, index=True)
    metadata_refreshed_at = Column(DateTime, nullable=True)
    metadata_provenance = Column(JSON, nullable=True)
    amfi_last_seen_at = Column(DateTime, nullable=True, index=True)
    amfi_scheme_type = Column(String(50), nullable=True)
    amfi_category = Column(String(200), nullable=True)
    fund_status = Column(String(20), nullable=True)  # active, discontinued, likely_closed
    fund_status_note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class DataRefreshRun(Base):
    """Persistent evidence for each official AMFI NAV synchronization."""
    __tablename__ = "data_refresh_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String(50), nullable=False, index=True)
    status = Column(String(20), nullable=False, index=True)
    started_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
    completed_at = Column(DateTime, nullable=True)
    official_nav_date = Column(DateTime, nullable=True)
    funds_in_db = Column(Integer, nullable=True)
    funds_matched = Column(Integer, nullable=True)
    funds_updated = Column(Integer, nullable=True)
    coverage_pct = Column(Float, nullable=True)
    details = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)


class AnalysisHistory(Base):
    __tablename__ = "analysis_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=True)
    analysis_type = Column(String(50), nullable=False)  # "fund", "portfolio", "suggestions"
    scheme_code = Column(String(20), nullable=True)  # for fund-level analysis
    input_data = Column(JSON, nullable=True)
    result = Column(JSON, nullable=False)
    ai_provider = Column(String(50), nullable=True)  # "groq" or "gemini"
    created_at = Column(DateTime, default=datetime.utcnow)


class DashboardVisit(Base):
    """Per-user dashboard visit state for meaningful return summaries."""
    __tablename__ = "dashboard_visits"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("user_profiles.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    last_visit_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    previous_visit_at = Column(DateTime, nullable=True)

    user = relationship("UserProfile")


class Transaction(Base):
    """Individual buy/sell transaction for a holding (SIP installment or lumpsum)."""
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint('units > 0', name='ck_txn_units_positive'),
        CheckConstraint('nav >= 0', name='ck_txn_nav_non_negative'),
        Index('ix_txn_sip_dedup', 'holding_id', 'txn_date', 'txn_type', 'is_auto',
              unique=True, postgresql_where=text("is_auto = true")),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    holding_id = Column(Integer, ForeignKey("portfolio_holdings.id", ondelete="CASCADE"), nullable=False, index=True)
    txn_date = Column(Date, nullable=False)
    txn_type = Column(String(10), nullable=False, default="buy")  # buy / sell
    amount = Column(Float, nullable=False)               # ₹ invested or redeemed
    nav = Column(Float, nullable=True)                    # NAV on txn_date
    units = Column(Float, nullable=True)                  # units = amount / nav
    is_auto = Column(Boolean, default=False)              # True if auto-generated by SIP tracker
    status = Column(String(20), default="confirmed")      # confirmed / pending / skipped
    created_at = Column(DateTime, default=datetime.utcnow)

    holding = relationship("PortfolioHolding", back_populates="transactions")


class PortfolioSnapshot(Base):
    """Daily snapshot of total portfolio value for performance tracking."""
    __tablename__ = "portfolio_snapshots"
    __table_args__ = (
        Index('ix_snapshots_user_date', 'user_id', 'snapshot_date'),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    snapshot_date = Column(Date, nullable=False, index=True)
    total_invested = Column(Float, nullable=False)
    total_current_value = Column(Float, nullable=False)
    total_gain = Column(Float, nullable=False)
    total_gain_pct = Column(Float, nullable=False)
    num_holdings = Column(Integer, nullable=False)
    per_fund = Column(JSON, nullable=True)  # [{scheme_code, invested, current_value, units, nav}]
    created_at = Column(DateTime, default=datetime.utcnow)


class WatchlistItem(Base):
    """Persisted watchlist — survives server restarts."""
    __tablename__ = "watchlist_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False)
    scheme_code = Column(String(20), nullable=False)
    scheme_name = Column(String(500), nullable=False)
    category = Column(String(100), nullable=True)
    nav_at_add = Column(Float, nullable=True)
    target_nav = Column(Float, nullable=True)
    alert_direction = Column(String(10), nullable=True)  # "below" or "above"
    is_triggered = Column(Boolean, default=False)
    triggered_at = Column(DateTime, nullable=True)
    email_sent = Column(Boolean, default=False)
    note = Column(String(1000), nullable=True)
    added_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("UserProfile")


class GoalFundMapping(Base):
    """Maps holdings to goals with allocation percentages."""
    __tablename__ = "goal_fund_mappings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False)
    goal_id = Column(Integer, ForeignKey("user_goals.id", ondelete="CASCADE"), nullable=False)
    holding_id = Column(Integer, ForeignKey("portfolio_holdings.id", ondelete="CASCADE"), nullable=False)
    allocation_pct = Column(Float, default=100.0)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("UserProfile")
    goal = relationship("UserGoal")
    holding = relationship("PortfolioHolding")


class Portfolio(Base):
    """Named portfolio (for multi-portfolio support)."""
    __tablename__ = "portfolios"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(200), nullable=False, default="My Portfolio")
    is_default = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("UserProfile")


class Review(Base):
    """User review/feedback submitted via ReviewGate."""
    __tablename__ = "reviews"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=True)
    rating = Column(Integer, nullable=True)  # 1-5 stars
    feedback = Column(Text, nullable=True)
    trigger = Column(String(50))  # "analysis" or "suggestions"
    skipped = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("UserProfile")


class SharedReport(Base):
    """Shareable portfolio snapshot with TTL."""
    __tablename__ = "shared_reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    share_id = Column(String(20), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id", ondelete="CASCADE"), nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)

    user = relationship("UserProfile")


class Donation(Base):
    """Track all donations — links guest_id or user_id to payment."""
    __tablename__ = "donations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guest_id = Column(String(100), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("user_profiles.id", ondelete="SET NULL"), nullable=True)
    amount = Column(Float, nullable=False)
    currency = Column(String(10), default="INR")
    tier = Column(String(20), default="try")  # try, monthly, annual, lifetime
    cashfree_order_id = Column(String(100), unique=True, nullable=False, index=True)
    payment_session_id = Column(String(200), nullable=True)
    status = Column(String(20), default="PENDING")  # PENDING, PAID, FAILED
    donated_until = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    paid_at = Column(DateTime, nullable=True)


class ScoringConfig(Base):
    """A user's saved Scoring Lab configuration (custom ranking weights).

    One row per user (guest or Firebase-authenticated). Stores the raw slider
    weights; normalisation to sum-1 happens at scoring time.
    """
    __tablename__ = "scoring_configs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer, ForeignKey("user_profiles.id", ondelete="CASCADE"),
        nullable=False, unique=True, index=True,
    )
    weights = Column(JSON, nullable=False)  # {returns, risk_adjusted, downside, cost, concentration, consistency}
    category = Column(String(50), nullable=True)  # optional default category to view
    settings = Column(JSON, nullable=True)  # optional knobs: filters + verdict_strictness + returns_horizon
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("UserProfile")
