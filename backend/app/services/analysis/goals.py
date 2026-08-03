"""Goal alignment checker for mutual fund portfolios.

Evaluates how well a user's portfolio aligns with their financial goals
and provides actionable recommendations to close any gaps.

Integrates Monte Carlo simulation for probability-based projections
and inflation-adjusted targets.
"""


class GoalAlignmentChecker:

    RETURN_ESTIMATES: dict[str, dict[str, float]] = {
        "Large Cap": {"conservative": 0.10, "moderate": 0.11, "aggressive": 0.12},
        "Flexi Cap": {"conservative": 0.11, "moderate": 0.12, "aggressive": 0.14},
        "Mid Cap": {"conservative": 0.12, "moderate": 0.14, "aggressive": 0.15},
        "Small Cap": {"conservative": 0.13, "moderate": 0.15, "aggressive": 0.18},
        "Index Funds": {"conservative": 0.10, "moderate": 0.11, "aggressive": 0.12},
        "Balanced Advantage": {"conservative": 0.08, "moderate": 0.09, "aggressive": 0.10},
        "Hybrid": {"conservative": 0.08, "moderate": 0.09, "aggressive": 0.10},
        "Conservative Hybrid": {"conservative": 0.07, "moderate": 0.08, "aggressive": 0.09},
        "Balanced": {"conservative": 0.08, "moderate": 0.09, "aggressive": 0.10},
        "Debt": {"conservative": 0.06, "moderate": 0.07, "aggressive": 0.08},
        "Liquid": {"conservative": 0.05, "moderate": 0.055, "aggressive": 0.06},
        "Overnight": {"conservative": 0.04, "moderate": 0.045, "aggressive": 0.05},
        "Ultra Short": {"conservative": 0.055, "moderate": 0.06, "aggressive": 0.065},
        "ELSS": {"conservative": 0.12, "moderate": 0.13, "aggressive": 0.15},
    }

    GOAL_FUND_MAP: dict[str, dict[str, list[str]]] = {
        "retirement": {
            "long": ["Large Cap", "Flexi Cap", "Index Funds"],
            "medium": ["Balanced Advantage", "Hybrid"],
        },
        "house": {
            "short": ["Debt", "Liquid", "Ultra Short"],
            "medium": ["Conservative Hybrid", "Large Cap"],
        },
        "education": {
            "long": ["Flexi Cap", "Mid Cap"],
            "medium": ["Large Cap", "Balanced"],
        },
        "emergency": {
            "any": ["Liquid", "Overnight", "Ultra Short"],
        },
        "tax_saving": {
            "any": ["ELSS"],
        },
        "wealth": {
            "long_aggressive": ["Flexi Cap", "Mid Cap", "Small Cap"],
            "long_conservative": ["Large Cap", "Flexi Cap"],
        },
    }

    def check_alignment(
        self,
        goals: list[dict],
        holdings: list[dict],
        user_profile: dict,
    ) -> list[dict]:
        """Check how well the portfolio aligns with each financial goal.

        Now includes:
        - Inflation-adjusted targets (5-6% annual CPI)
        - Monte Carlo probability projections
        - SIP step-up recommendations
        - Withdrawal-aware goals for retirement

        Args:
            goals: List of dicts with keys goal_type, target_amount, timeline_years.
            holdings: List of dicts with keys scheme_name, category,
                      invested_amount, return_3y, is_sip, sip_amount.
            user_profile: Dict with monthly_salary, monthly_commitment,
                          risk_tolerance.

        Returns:
            Per-goal alignment report with projections and suggestions.
        """
        risk_tolerance = user_profile.get("risk_tolerance", "moderate")
        monthly_salary = user_profile.get("monthly_salary", 0)
        monthly_commitment = user_profile.get("monthly_commitment", 0)
        available_monthly = max(monthly_salary - monthly_commitment, 0)

        # Pre-assign each holding to at most ONE goal (the first goal whose
        # suitable fund types match its category) so the same money is never
        # counted toward multiple goals.
        goal_suitable = [
            self.get_suitable_fund_types(
                g.get("goal_type", "").lower(), g.get("timeline_years", 0), risk_tolerance,
            )
            for g in goals
        ]
        holding_goal: dict[int, int] = {}
        for hi, h in enumerate(holdings):
            for gi, suitable in enumerate(goal_suitable):
                if self._holding_matches_types(h.get("category", ""), suitable):
                    holding_goal[hi] = gi
                    break
        assigned = set(holding_goal)
        unassigned_invested = sum(
            h.get("invested_amount", 0) for hi, h in enumerate(holdings) if hi not in assigned
        )
        unassigned_sip = sum(
            h.get("sip_amount", 0) for hi, h in enumerate(holdings)
            if hi not in assigned and h.get("is_sip")
        )
        matched_goals = set(holding_goal.values())
        unmatched_goal_count = max(
            1, sum(1 for gi in range(len(goals)) if gi not in matched_goals)
        )

        results: list[dict] = []
        for gi, goal in enumerate(goals):
            goal_type = goal.get("goal_type", "").lower()
            target_amount = goal.get("target_amount", 0)
            timeline_years = goal.get("timeline_years", 0)
            inflation_rate = goal.get("inflation_rate", 0.06)  # default 6%

            # Inflation-adjusted target
            inflation_adjusted_target = self._inflate_target(
                target_amount, inflation_rate, timeline_years
            )

            suitable_types = self.get_suitable_fund_types(
                goal_type, timeline_years, risk_tolerance,
            )

            # Sum only the holdings earmarked to THIS goal (no double counting).
            current_allocation = 0.0
            current_sip = 0.0
            matched_any = False
            for hi, h in enumerate(holdings):
                if holding_goal.get(hi) == gi:
                    current_allocation += h.get("invested_amount", 0)
                    matched_any = True
                    if h.get("is_sip"):
                        current_sip += h.get("sip_amount", 0)

            # If this goal matched no holdings, attribute an even share of the
            # still-unassigned money so a new investor still sees a projection.
            if not matched_any and unassigned_invested > 0:
                current_allocation = unassigned_invested / unmatched_goal_count
                current_sip = unassigned_sip / unmatched_goal_count

            avg_return = self._weighted_expected_return(
                suitable_types, risk_tolerance,
            )

            projected = self.calculate_projected_value(
                current_allocation, current_sip, avg_return, timeline_years,
            )

            # Use inflation-adjusted target for gap calculation
            gap_amount = max(inflation_adjusted_target - projected, 0)
            gap_pct = (gap_amount / inflation_adjusted_target * 100) if inflation_adjusted_target > 0 else 0.0

            recommended_sip = self.calculate_required_sip(
                inflation_adjusted_target, current_allocation, avg_return, timeline_years,
            )
            recommended_sip = max(recommended_sip - current_sip, 0)

            # Monte Carlo probability (lightweight)
            probability = self._estimate_goal_probability(
                current_allocation, current_sip, avg_return,
                timeline_years, inflation_adjusted_target,
            )

            # SIP step-up recommendation
            step_up_sip = self._calculate_step_up_sip(
                inflation_adjusted_target, current_allocation, avg_return,
                timeline_years, step_up_pct=0.10,
            )

            alignment_score = self._compute_alignment_score(
                projected, inflation_adjusted_target, suitable_types, holdings, timeline_years,
            )

            suggestions = self._generate_suggestions(
                goal_type, gap_amount, gap_pct, recommended_sip,
                suitable_types, holdings, available_monthly, timeline_years,
            )

            # Add inflation-aware suggestions
            if inflation_rate > 0 and timeline_years > 3:
                real_target_diff = inflation_adjusted_target - target_amount
                suggestions.insert(0,
                    f"After {inflation_rate*100:.0f}% annual inflation, your ₹{target_amount:,.0f} "
                    f"target becomes ₹{inflation_adjusted_target:,.0f} in {timeline_years} years "
                    f"(+₹{real_target_diff:,.0f})."
                )

            if step_up_sip > 0 and step_up_sip < recommended_sip:
                suggestions.append(
                    f"With a 10% annual SIP step-up, you'd only need ₹{step_up_sip:,.0f}/month "
                    f"to start (vs ₹{recommended_sip:,.0f} flat SIP)."
                )

            # Withdrawal warning for retirement
            if goal_type == "retirement" and timeline_years > 0:
                safe_withdrawal = inflation_adjusted_target * 0.04 / 12
                suggestions.append(
                    f"At 4% safe withdrawal rate, this corpus supports "
                    f"₹{safe_withdrawal:,.0f}/month in retirement."
                )

            results.append({
                "goal_type": goal.get("goal_type", ""),
                "target_amount": target_amount,
                "inflation_adjusted_target": round(inflation_adjusted_target, 2),
                "timeline_years": timeline_years,
                "current_allocation": round(current_allocation, 2),
                "projected_value": round(projected, 2),
                "gap_amount": round(gap_amount, 2),
                "gap_pct": round(gap_pct, 2),
                "recommended_monthly_sip": round(recommended_sip, 2),
                "step_up_sip_start": round(step_up_sip, 2) if step_up_sip > 0 else None,
                "goal_probability_pct": round(probability, 1),
                "suitable_fund_types": suitable_types,
                "alignment_score": alignment_score,
                "suggestions": suggestions,
            })

        return results

    @staticmethod
    def _holding_matches_types(holding_category: str, suitable_types: list[str]) -> bool:
        """Forgiving match between a stored fund category and goal fund labels.

        Stored categories look like "Equity Scheme - Large Cap Fund" while the
        goal map uses short labels like "Large Cap", so we match on keywords
        rather than exact strings (the old exact `in` check never matched).
        """
        hc = (holding_category or "").lower()
        if not hc:
            return False
        for label in suitable_types:
            kw = (label or "").lower().strip()
            if not kw:
                continue
            if kw in hc:
                return True
            if kw == "index funds" and "index" in hc:
                return True
            if kw == "elss" and ("elss" in hc or "tax" in hc):
                return True
            if kw == "balanced advantage" and ("balanced advantage" in hc or "dynamic asset" in hc):
                return True
        return False

    def get_suitable_fund_types(
        self,
        goal_type: str,
        timeline_years: int,
        risk_tolerance: str,
    ) -> list[str]:
        """Return fund categories suitable for a goal, timeline, and risk level."""
        goal_type = goal_type.lower()
        risk_tolerance = risk_tolerance.lower() if risk_tolerance else "moderate"

        if goal_type == "emergency":
            return list(self.GOAL_FUND_MAP["emergency"]["any"])

        if goal_type == "tax_saving":
            return list(self.GOAL_FUND_MAP["tax_saving"]["any"])

        if goal_type == "retirement":
            if timeline_years > 15:
                funds = list(self.GOAL_FUND_MAP["retirement"]["long"])
            else:
                funds = list(self.GOAL_FUND_MAP["retirement"]["medium"])
            return self._adjust_for_risk(funds, risk_tolerance)

        if goal_type == "house":
            if timeline_years < 5:
                return list(self.GOAL_FUND_MAP["house"]["short"])
            return self._adjust_for_risk(
                list(self.GOAL_FUND_MAP["house"]["medium"]), risk_tolerance,
            )

        if goal_type == "education":
            if timeline_years > 10:
                funds = list(self.GOAL_FUND_MAP["education"]["long"])
            else:
                funds = list(self.GOAL_FUND_MAP["education"]["medium"])
            return self._adjust_for_risk(funds, risk_tolerance)

        if goal_type == "wealth":
            if timeline_years > 10:
                if risk_tolerance == "aggressive":
                    return list(self.GOAL_FUND_MAP["wealth"]["long_aggressive"])
                return list(self.GOAL_FUND_MAP["wealth"]["long_conservative"])
            # Shorter-horizon wealth: fall back to balanced options
            return self._adjust_for_risk(
                ["Large Cap", "Balanced Advantage"], risk_tolerance,
            )

        # Unknown goal type: return a sensible default
        if timeline_years > 10:
            return self._adjust_for_risk(["Large Cap", "Flexi Cap"], risk_tolerance)
        if timeline_years >= 5:
            return self._adjust_for_risk(["Large Cap", "Balanced"], risk_tolerance)
        return ["Debt", "Liquid", "Ultra Short"]

    @staticmethod
    def calculate_projected_value(
        current_investment: float,
        monthly_sip: float,
        expected_return: float,
        years: float,
    ) -> float:
        """Project future portfolio value using compound interest.

        FV = current * (1+r)^n  +  sip * [((1+r/12)^(12*n) - 1) / (r/12)]
        """
        if years <= 0:
            return current_investment

        r = expected_return
        n = years

        lumpsum_fv = current_investment * ((1 + r) ** n)

        if r == 0:
            sip_fv = monthly_sip * 12 * n
        else:
            monthly_r = r / 12
            total_months = 12 * n
            sip_fv = monthly_sip * (((1 + monthly_r) ** total_months - 1) / monthly_r)

        return lumpsum_fv + sip_fv

    @staticmethod
    def calculate_required_sip(
        target_amount: float,
        current_investment: float,
        expected_return: float,
        years: float,
    ) -> float:
        """Calculate monthly SIP needed to reach target_amount."""
        if years <= 0:
            shortfall = target_amount - current_investment
            return max(shortfall, 0)

        r = expected_return
        n = years

        lumpsum_fv = current_investment * ((1 + r) ** n)
        remaining = target_amount - lumpsum_fv

        if remaining <= 0:
            return 0.0

        if r == 0:
            return remaining / (12 * n)

        monthly_r = r / 12
        total_months = 12 * n
        sip_factor = ((1 + monthly_r) ** total_months - 1) / monthly_r

        return remaining / sip_factor

    def get_expected_return(
        self,
        fund_category: str,
        risk_tolerance: str,
    ) -> float:
        """Return annualised expected return for a fund category and risk level."""
        risk_tolerance = (risk_tolerance or "moderate").lower()
        category_map = self.RETURN_ESTIMATES.get(fund_category)
        if category_map is None:
            # Fall back to a conservative generic estimate
            return {"conservative": 0.08, "moderate": 0.10, "aggressive": 0.12}.get(
                risk_tolerance, 0.10,
            )
        return category_map.get(risk_tolerance, category_map.get("moderate", 0.10))

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _weighted_expected_return(
        self,
        fund_types: list[str],
        risk_tolerance: str,
    ) -> float:
        """Average expected return across a list of fund categories."""
        if not fund_types:
            return 0.10
        total = sum(
            self.get_expected_return(ft, risk_tolerance) for ft in fund_types
        )
        return total / len(fund_types)

    @staticmethod
    def _adjust_for_risk(
        funds: list[str],
        risk_tolerance: str,
    ) -> list[str]:
        """Tweak fund list based on risk appetite."""
        if risk_tolerance == "aggressive":
            # Add higher-risk options when not already present
            extras = ["Mid Cap", "Small Cap"]
            for e in extras:
                if e not in funds:
                    funds.append(e)
        elif risk_tolerance == "conservative":
            # Remove higher-risk options, ensure a stable option is present
            funds = [f for f in funds if f not in ("Small Cap", "Mid Cap")]
            if not funds:
                funds = ["Large Cap"]
        return funds

    @staticmethod
    def _inflate_target(
        target: float,
        inflation_rate: float,
        years: float,
    ) -> float:
        """Calculate inflation-adjusted target amount.

        ₹50L today at 6% inflation for 10 years = ₹89.5L.
        """
        if years <= 0 or inflation_rate <= 0:
            return target
        return target * ((1 + inflation_rate) ** years)

    @staticmethod
    def _estimate_goal_probability(
        current: float,
        monthly_sip: float,
        expected_return: float,
        years: float,
        target: float,
        n_simulations: int = 2000,
    ) -> float:
        """Quick Monte Carlo to estimate probability of reaching goal.

        Uses GBM with monthly steps. Returns probability as 0-100.
        """
        import numpy as np

        if years <= 0 or target <= 0:
            return 100.0 if current >= target else 0.0

        # Estimate volatility from return level
        vol_map = {
            0.06: 0.04, 0.07: 0.05, 0.08: 0.06,
            0.09: 0.08, 0.10: 0.12, 0.11: 0.14,
            0.12: 0.16, 0.13: 0.18, 0.14: 0.20,
            0.15: 0.22, 0.18: 0.25,
        }
        # Find closest volatility estimate
        closest_r = min(vol_map.keys(), key=lambda k: abs(k - expected_return))
        annual_vol = vol_map[closest_r]

        monthly_r = expected_return / 12
        monthly_vol = annual_vol / (12 ** 0.5)
        months = int(years * 12)

        rng = np.random.default_rng(42)
        successes = 0

        for _ in range(n_simulations):
            value = current
            for _ in range(months):
                shock = rng.normal(monthly_r, monthly_vol)
                value = value * (1 + shock) + monthly_sip
            if value >= target:
                successes += 1

        return successes / n_simulations * 100

    @staticmethod
    def _calculate_step_up_sip(
        target: float,
        current: float,
        expected_return: float,
        years: float,
        step_up_pct: float = 0.10,
    ) -> float:
        """Calculate starting SIP with annual step-up to reach target.

        Binary search for the starting SIP amount where annual
        10% increases reach the target.

        Returns 0 if no SIP needed.
        """
        if years <= 0:
            return max(target - current, 0)

        months = int(years * 12)
        monthly_r = expected_return / 12

        def simulate(start_sip: float) -> float:
            value = current
            sip = start_sip
            for m in range(months):
                if m > 0 and m % 12 == 0:
                    sip *= (1 + step_up_pct)
                value = value * (1 + monthly_r) + sip
            return value

        # Check if no SIP needed
        if simulate(0) >= target:
            return 0.0

        # Binary search
        lo, hi = 0.0, target / max(months, 1)
        for _ in range(30):
            mid = (lo + hi) / 2
            if simulate(mid) >= target:
                hi = mid
            else:
                lo = mid

        return round(hi, 2)

    @staticmethod
    def _compute_alignment_score(
        projected: float,
        target: float,
        suitable_types: list[str],
        holdings: list[dict],
        timeline_years: int,
    ) -> int:
        """Score 1-10 indicating how well the portfolio aligns with the goal."""
        if target <= 0:
            return 5

        ratio = projected / target if target else 0
        # Base score from projected vs target (0-6 points)
        if ratio >= 1.0:
            base = 6
        elif ratio >= 0.75:
            base = 5
        elif ratio >= 0.5:
            base = 4
        elif ratio >= 0.25:
            base = 3
        else:
            base = 1

        # Category match bonus (0-3 points)
        matching = sum(
            1 for h in holdings
            if GoalAlignmentChecker._holding_matches_types(h.get("category", ""), suitable_types)
        )
        total = len(holdings) if holdings else 1
        match_ratio = matching / total
        cat_bonus = round(match_ratio * 3)

        # Timeline bonus: longer horizons give more room (0-1 point)
        time_bonus = 1 if timeline_years >= 5 else 0

        return max(1, min(10, base + cat_bonus + time_bonus))

    @staticmethod
    def _generate_suggestions(
        goal_type: str,
        gap_amount: float,
        gap_pct: float,
        recommended_sip: float,
        suitable_types: list[str],
        holdings: list[dict],
        available_monthly: float,
        timeline_years: int,
    ) -> list[str]:
        """Produce human-readable suggestions to improve alignment."""
        suggestions: list[str] = []

        if gap_amount <= 0:
            suggestions.append(
                "Your current portfolio is on track to meet this goal."
            )
            return suggestions

        suggestions.append(
            f"There is a projected shortfall of ₹{gap_amount:,.0f} ({gap_pct:.1f}%)."
        )

        if recommended_sip > 0:
            suggestions.append(
                f"Consider a monthly SIP of ₹{recommended_sip:,.0f} in "
                f"{', '.join(suitable_types)} funds."
            )

        if available_monthly > 0 and recommended_sip > available_monthly:
            suggestions.append(
                "The required SIP exceeds your available surplus. "
                "Consider extending your timeline or revising the target."
            )

        missing = [
            ft for ft in suitable_types
            if not any(
                GoalAlignmentChecker._holding_matches_types(h.get("category", ""), [ft])
                for h in holdings
            )
        ]
        if missing:
            suggestions.append(
                f"Add exposure to: {', '.join(missing)}."
            )

        if goal_type == "emergency":
            suggestions.append(
                "Keep emergency funds in highly liquid instruments "
                "for quick access."
            )

        if goal_type == "tax_saving":
            suggestions.append(
                "ELSS funds have a 3-year lock-in but offer tax benefits "
                "under Section 80C."
            )

        if timeline_years <= 3 and any(
            ft in suitable_types for ft in ("Mid Cap", "Small Cap")
        ):
            suggestions.append(
                "Short timelines are risky for equity-heavy allocations; "
                "consider shifting to debt or hybrid funds."
            )

        return suggestions
