"""Cost analysis module for mutual funds — expense ratios, exit loads, taxes, and total cost of ownership."""


class CostAnalyzer:
    """Analyzes fund costs and their impact on investor returns."""

    @staticmethod
    def analyze_expense_ratio(expense_ratio: float, category_avg: float, aum_cr: float) -> dict:
        """Analyze a fund's expense ratio relative to its category.

        Args:
            expense_ratio: Fund's expense ratio as a percentage (e.g., 1.5 for 1.5%).
            category_avg: Category average expense ratio as a percentage.
            aum_cr: Assets Under Management in crores (used for context).

        Returns:
            Dict with expense_ratio, category_avg, difference, rating,
            annual_cost_per_lakh, and assessment.
        """
        difference = round(expense_ratio - category_avg, 4)

        if expense_ratio < 0.5:
            rating = "Excellent"
        elif expense_ratio < 1.0:
            rating = "Good"
        elif expense_ratio < 1.5:
            rating = "Average"
        elif expense_ratio < 2.0:
            rating = "Expensive"
        else:
            rating = "Very Expensive"

        annual_cost_per_lakh = round(expense_ratio * 1000, 2)  # per ₹1,00,000

        if difference < 0:
            assessment = (
                f"This fund charges {abs(difference):.2f}% less than the category average. "
                f"With an AUM of ₹{aum_cr:.0f} Cr, the fund benefits from economies of scale."
            )
        elif difference == 0:
            assessment = "This fund charges exactly the category average expense ratio."
        else:
            assessment = (
                f"This fund charges {difference:.2f}% more than the category average. "
                f"Consider whether the higher cost is justified by superior performance."
            )

        return {
            "expense_ratio": expense_ratio,
            "category_avg": category_avg,
            "difference": difference,
            "rating": rating,
            "annual_cost_per_lakh": annual_cost_per_lakh,
            "assessment": assessment,
        }

    @staticmethod
    def calculate_cost_adjusted_returns(returns_dict: dict, expense_ratio: float) -> dict:
        """Reduce reported returns by the expense ratio drag.

        Args:
            returns_dict: Dict with keys return_1y, return_3y, return_5y
                          (values as decimals, e.g. 0.12 for 12%).
            expense_ratio: Expense ratio as a percentage (e.g. 1.5 for 1.5%).

        Returns:
            Dict with cost-adjusted returns for each period and
            cost_drag_5y (wealth lost to fees on ₹10L over 5 years).
        """
        expense_decimal = expense_ratio / 100.0
        result: dict = {}

        for key in ("return_1y", "return_3y", "return_5y"):
            raw = returns_dict.get(key)
            if raw is not None:
                result[key] = round(raw - expense_decimal, 6)
            else:
                result[key] = None

        # Cost drag on ₹10L over 5 years
        invested = 10_00_000  # ₹10 lakh
        return_5y = returns_dict.get("return_5y")
        if return_5y is not None:
            value_without_cost = invested * (1 + return_5y) ** 5
            value_with_cost = invested * (1 + return_5y - expense_decimal) ** 5
            result["cost_drag_5y"] = round(value_without_cost - value_with_cost, 2)
        else:
            result["cost_drag_5y"] = None

        return result

    @staticmethod
    def calculate_exit_load_impact(
        invested_amount: float,
        exit_load_pct: float,
        holding_period_months: int,
        exit_load_period_months: int = 12,
    ) -> dict:
        """Calculate the impact of exit load on an investment.

        Args:
            invested_amount: Amount invested in ₹.
            exit_load_pct: Exit load as a percentage (e.g. 1.0 for 1%).
            holding_period_months: How long the investor has held the fund.
            exit_load_period_months: Period within which exit load applies (default 12 months).

        Returns:
            Dict with exit_load_applicable, exit_load_amount,
            effective_return_reduction, and recommendation.
        """
        applicable = holding_period_months < exit_load_period_months

        if applicable:
            exit_load_amount = round(invested_amount * exit_load_pct / 100.0, 2)
            # Annualize the one-time exit load over the holding period
            holding_years = holding_period_months / 12.0 if holding_period_months > 0 else 1.0
            effective_return_reduction = round(exit_load_pct / holding_years, 4)
            months_remaining = exit_load_period_months - holding_period_months
            recommendation = (
                f"Hold for {months_remaining} more month(s) to avoid the "
                f"{exit_load_pct}% exit load of ₹{exit_load_amount:,.2f}."
            )
        else:
            exit_load_amount = 0.0
            effective_return_reduction = 0.0
            recommendation = "No exit load applicable. You may redeem without penalty."

        return {
            "exit_load_applicable": applicable,
            "exit_load_amount": exit_load_amount,
            "effective_return_reduction": effective_return_reduction,
            "recommendation": recommendation,
        }

    @staticmethod
    def estimate_tax_drag(
        returns_1y: float,
        holding_period_months: int,
        invested_amount: float,
        fund_type: str = "equity",
        slab_rate: float = 30.0,
    ) -> dict:
        """Estimate tax impact on mutual fund gains under Indian tax rules.

        Args:
            returns_1y: Annualized return as a decimal (e.g. 0.12 for 12%).
            holding_period_months: Holding period in months.
            invested_amount: Amount invested in ₹.
            fund_type: 'equity' or 'debt'.
            slab_rate: Investor's income-tax slab rate as % (used for debt funds).

        Returns:
            Dict with tax_type, estimated_gains, estimated_tax,
            post_tax_return, and recommendation.
        """
        holding_years = holding_period_months / 12.0
        total_return = (1 + returns_1y) ** holding_years - 1
        estimated_gains = round(invested_amount * total_return, 2)

        if fund_type == "debt":
            # Post April 2023: debt fund gains taxed at slab rate regardless of holding period
            tax_type = "Slab"
            tax_rate = slab_rate / 100.0
            estimated_tax = round(max(estimated_gains, 0) * tax_rate, 2)
            recommendation = (
                "Debt fund gains are taxed at your income-tax slab rate "
                "irrespective of holding period (post April 2023 rules)."
            )
        elif holding_period_months > 12:
            # Equity LTCG: 10% on gains exceeding ₹1L
            tax_type = "LTCG"
            taxable_gains = max(estimated_gains - 1_00_000, 0)
            tax_rate = 0.10
            estimated_tax = round(taxable_gains * tax_rate, 2)
            if estimated_gains <= 1_00_000:
                recommendation = (
                    "Your gains are below the ₹1L LTCG exemption limit. No tax payable."
                )
            else:
                recommendation = (
                    f"LTCG of 10% applies on gains exceeding ₹1,00,000. "
                    f"Taxable gains: ₹{taxable_gains:,.2f}."
                )
        else:
            # Equity STCG: 15%
            tax_type = "STCG"
            tax_rate = 0.15
            estimated_tax = round(max(estimated_gains, 0) * tax_rate, 2)
            months_remaining = 12 - holding_period_months + 1
            recommendation = (
                f"Hold {months_remaining} more month(s) to qualify for LTCG "
                f"(10% on gains > ₹1L) instead of STCG at 15%."
            )

        # Post-tax return (annualized)
        net_gains = estimated_gains - estimated_tax
        if invested_amount > 0 and holding_years > 0:
            post_tax_total = (invested_amount + net_gains) / invested_amount
            post_tax_return = round(post_tax_total ** (1 / holding_years) - 1, 6)
        else:
            post_tax_return = 0.0

        return {
            "tax_type": tax_type,
            "estimated_gains": estimated_gains,
            "estimated_tax": estimated_tax,
            "post_tax_return": post_tax_return,
            "recommendation": recommendation,
        }

    @staticmethod
    def calculate_total_cost_of_ownership(
        expense_ratio: float,
        exit_load: float,
        tax_drag: float,
        years: int = 5,
    ) -> dict:
        """Combine all costs into a single total-cost-of-ownership picture.

        Args:
            expense_ratio: Annual expense ratio as a percentage (e.g. 1.5).
            exit_load: One-time exit load as a percentage (e.g. 1.0).
            tax_drag: Estimated annualized tax drag as a percentage (e.g. 0.5).
            years: Investment horizon in years (default 5).

        Returns:
            Dict with total_cost_pct, total_cost_amount_per_lakh,
            cost_breakdown, and rating.
        """
        # Annualize exit load over the holding period
        annualized_exit_load = exit_load / years if years > 0 else exit_load
        total_cost_pct = round(expense_ratio + annualized_exit_load + tax_drag, 4)
        total_cost_amount_per_lakh = round(total_cost_pct * 1000, 2)  # per ₹1,00,000

        if total_cost_pct < 1.0:
            rating = "Low Cost"
        elif total_cost_pct < 2.0:
            rating = "Moderate Cost"
        elif total_cost_pct < 3.0:
            rating = "High Cost"
        else:
            rating = "Very High Cost"

        return {
            "total_cost_pct": total_cost_pct,
            "total_cost_amount_per_lakh": total_cost_amount_per_lakh,
            "cost_breakdown": {
                "expense": expense_ratio,
                "exit_load": round(annualized_exit_load, 4),
                "tax": tax_drag,
            },
            "rating": rating,
        }

    @staticmethod
    def compare_funds_by_cost(funds: list[dict]) -> list[dict]:
        """Rank funds by cost-adjusted returns to find best value for money.

        Args:
            funds: List of dicts, each with keys:
                   scheme_name (str), expense_ratio (float, %),
                   return_3y (float, decimal), exit_load (float, %).

        Returns:
            Sorted list (best first) with cost_adjusted_return_3y,
            annual_cost_per_lakh, and rank for each fund.
        """
        scored: list[dict] = []
        for fund in funds:
            expense = fund.get("expense_ratio", 0.0)
            ret_3y = fund.get("return_3y")
            exit_load = fund.get("exit_load", 0.0)

            expense_decimal = expense / 100.0
            cost_adjusted = round(ret_3y - expense_decimal, 6) if ret_3y is not None else None
            annual_cost = round(expense * 1000, 2)
            # Annualize exit load over 3 years for a fair comparison
            annualized_exit = round(exit_load / 3.0, 4) if exit_load else 0.0

            scored.append({
                "scheme_name": fund.get("scheme_name", ""),
                "expense_ratio": expense,
                "return_3y": ret_3y,
                "exit_load": exit_load,
                "cost_adjusted_return_3y": cost_adjusted,
                "annual_cost_per_lakh": annual_cost,
                "annualized_exit_load": annualized_exit,
            })

        # Sort by cost-adjusted return descending; None values go last
        scored.sort(
            key=lambda x: x["cost_adjusted_return_3y"] if x["cost_adjusted_return_3y"] is not None else float("-inf"),
            reverse=True,
        )

        for i, entry in enumerate(scored, start=1):
            entry["rank"] = i

        return scored


def calculate_direct_savings(regular_er: float, direct_er: float, invested_amount: float, expected_return_pct: float = 12.0) -> dict:
    """Calculate savings from switching regular to direct plan."""
    er_diff = regular_er - direct_er
    if er_diff <= 0:
        return {"savings_5yr": 0, "savings_10yr": 0, "savings_20yr": 0, "switch_recommended": False, "er_difference": 0}

    savings = {}
    for years in [5, 10, 20]:
        value_regular = invested_amount * ((1 + (expected_return_pct - regular_er) / 100) ** years)
        value_direct = invested_amount * ((1 + (expected_return_pct - direct_er) / 100) ** years)
        savings[f"savings_{years}yr"] = round(value_direct - value_regular, 0)

    return {
        **savings,
        "regular_er": regular_er,
        "direct_er": direct_er,
        "er_difference": round(er_diff, 2),
        "switch_recommended": er_diff > 0.3,
        "annual_savings_pct": round(er_diff, 2),
    }
