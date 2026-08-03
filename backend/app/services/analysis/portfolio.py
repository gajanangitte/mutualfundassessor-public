"""Portfolio-level analysis: overlap detection, concentration, and diversification."""

from collections import defaultdict

import numpy as np


class PortfolioAnalyzer:
    """Detects portfolio-level issues like fund overlap, concentration, and diversification."""

    @staticmethod
    def detect_overlap(funds: list[dict]) -> list[dict]:
        """Find common stocks held across multiple funds.

        Args:
            funds: List of dicts with {scheme_code, scheme_name, invested_amount,
                   top_holdings: [{name, percentage}]}.

        Returns:
            List of overlapping stocks sorted by combined weight descending.
            combined_weight is the stock's effective weight in the overall portfolio.
        """
        # Calculate total portfolio value to weight each fund's contribution
        total_invested = sum(float(f.get("invested_amount", 0) or 0) for f in funds)
        if total_invested == 0:
            return []
        stock_map: dict[str, list[dict]] = defaultdict(list)

        for fund in funds:
            scheme_name = fund.get("scheme_name", "Unknown")
            invested = float(fund.get("invested_amount", 0) or 0)
            # Fund's share of total portfolio (0-1)
            fund_weight = (invested / total_invested) if total_invested > 0 else (1.0 / len(funds))
            for holding in fund.get("top_holdings") or []:
                name = (holding.get("name") or holding.get("stock") or "").strip().lower()
                pct = float(holding.get("percentage") or holding.get("weight", 0) or 0)
                if name:
                    # Portfolio-level weight = stock's weight in fund × fund's weight in portfolio
                    portfolio_weight = pct * fund_weight
                    stock_map[name].append({
                        "fund_name": scheme_name,
                        "weight_in_fund": pct,
                        "portfolio_weight": portfolio_weight,
                    })

        overlaps: list[dict] = []
        for stock, entries in stock_map.items():
            if len(entries) < 2:
                continue
            combined = round(sum(e["portfolio_weight"] for e in entries), 2)
            fund_names = [e["fund_name"] for e in entries]
            overlaps.append({
                "stock": stock.title(),
                "funds": fund_names,
                "combined_weight": combined,
                "fund_weights": [
                    {"fund": e["fund_name"], "weight": round(e["weight_in_fund"], 2)}
                    for e in entries
                ],
            })

        overlaps.sort(key=lambda x: x["combined_weight"], reverse=True)
        return overlaps

    @staticmethod
    def calculate_sector_concentration(funds: list[dict]) -> dict:
        """Calculate weighted sector allocation across the portfolio.

        Args:
            funds: List of dicts with {scheme_name, sector_allocation: [{sector, percentage}],
                   invested_amount}.

        Returns:
            Dict with {sectors: [{sector, percentage}], warnings: [str]}.
        """
        total_invested = sum(float(f.get("invested_amount", 0) or 0) for f in funds)
        if total_invested <= 0:
            return {"sectors": [], "warnings": ["No investment data available."]}

        sector_weights: dict[str, float] = defaultdict(float)

        for fund in funds:
            amount = float(fund.get("invested_amount", 0) or 0)
            if amount <= 0:
                continue
            weight = amount / total_invested
            for alloc in fund.get("sector_allocation") or []:
                sector = (alloc.get("sector") or "").strip()
                pct = float(alloc.get("percentage") or alloc.get("weight", 0) or 0)
                if sector:
                    sector_weights[sector] += pct * weight

        sectors = [
            {"sector": s, "percentage": round(p, 2)}
            for s, p in sorted(sector_weights.items(), key=lambda x: x[1], reverse=True)
        ]

        warnings: list[str] = []
        for entry in sectors:
            if entry["percentage"] > 30:
                warnings.append(
                    f"High concentration in {entry['sector']}: "
                    f"{entry['percentage']}% of portfolio (threshold: 30%)."
                )

        return {"sectors": sectors, "warnings": warnings}

    @staticmethod
    def calculate_market_cap_distribution(funds: list[dict]) -> dict:
        """Calculate weighted market-cap distribution across the portfolio.

        Args:
            funds: List of dicts with {scheme_name,
                   market_cap_allocation: {large_cap, mid_cap, small_cap}, invested_amount}.

        Returns:
            Dict with {large_cap, mid_cap, small_cap, classification}.
        """
        total_invested = sum(float(f.get("invested_amount", 0) or 0) for f in funds)
        if total_invested <= 0:
            return {
                "large_cap": 0.0,
                "mid_cap": 0.0,
                "small_cap": 0.0,
                "classification": "Unknown",
            }

        large = mid = small = 0.0

        for fund in funds:
            amount = float(fund.get("invested_amount", 0) or 0)
            if amount <= 0:
                continue
            weight = amount / total_invested
            cap = fund.get("market_cap_allocation") or {}
            large += float(cap.get("large_cap", 0) or 0) * weight
            mid += float(cap.get("mid_cap", 0) or 0) * weight
            small += float(cap.get("small_cap", 0) or 0) * weight

        large = round(large, 2)
        mid = round(mid, 2)
        small = round(small, 2)

        if large > 70:
            classification = "Conservative"
        elif mid + small > 50:
            classification = "Aggressive"
        else:
            classification = "Moderate"

        return {
            "large_cap": large,
            "mid_cap": mid,
            "small_cap": small,
            "classification": classification,
        }

    @staticmethod
    def calculate_diversification_score(
        overlap_data: list[dict],
        sector_data: dict,
        market_cap_data: dict,
        num_funds: int,
        correlation_data: dict | None = None,
        funds: list[dict] | None = None,
    ) -> float:
        """Score portfolio diversification from 1 to 10 using HHI,
        eigenvalue-based effective diversification, MCTR, and AMC concentration.

        Combines:
        1. HHI (Herfindahl-Hirschman Index) for sector concentration
        2. Eigenvalue-based effective fund count (if correlation data available)
        3. Stock overlap penalty
        4. Market-cap skew
        5. AMC concentration penalty

        Returns:
            Float between 1.0 and 10.0 (10 = perfectly diversified).
        """
        score = 10.0

        # --- Fund count penalty ---
        if num_funds < 3:
            score -= min(3.0, (3 - num_funds) * 1.5)
        elif num_funds > 15:
            score -= min(2.0, (num_funds - 15) * 0.5)

        # --- HHI for sector concentration (replaces simple threshold) ---
        sectors = (sector_data or {}).get("sectors", [])
        if sectors:
            total_pct = sum(s.get("percentage", 0) for s in sectors)
            if total_pct > 0:
                weights = [s.get("percentage", 0) / total_pct for s in sectors]
                hhi = sum(w ** 2 for w in weights)
                # HHI ranges from 1/n (perfect) to 1 (single sector)
                # Penalty: HHI > 0.25 (moderate), > 0.5 (severe)
                if hhi > 0.5:
                    score -= 2.0
                elif hhi > 0.35:
                    score -= 1.2
                elif hhi > 0.25:
                    score -= 0.6

        # --- Overlap penalty (weighted by portfolio impact) ---
        for item in overlap_data:
            combined = item.get("combined_weight", 0)
            fund_count = len(item.get("funds", []))
            if combined > 10:
                score -= 0.4
            elif combined > 5:
                score -= 0.15
            if fund_count > 3:
                score -= 0.2
        score = max(score, 2.0)  # don't let overlap alone tank the score

        # --- Eigenvalue-based effective diversification ---
        if correlation_data:
            matrix = correlation_data.get("matrix", {})
            fund_names = list(matrix.keys())
            n = len(fund_names)
            if n >= 2:
                corr = np.zeros((n, n))
                for i, fi in enumerate(fund_names):
                    for j, fj in enumerate(fund_names):
                        corr[i][j] = matrix.get(fi, {}).get(fj, 1.0 if i == j else 0.0)
                eigenvalues = np.linalg.eigvalsh(corr)
                eigenvalues = np.maximum(eigenvalues, 0)
                ev_sum = float(np.sum(eigenvalues))
                ev_sq_sum = float(np.sum(eigenvalues ** 2))
                effective = (ev_sum ** 2) / ev_sq_sum if ev_sq_sum > 0 else n
                efficiency = effective / n

                if efficiency < 0.3:
                    score -= 2.0  # very poor — many funds move together
                elif efficiency < 0.5:
                    score -= 1.0
                elif efficiency >= 0.8:
                    score += 0.5  # bonus for excellent diversification

        # --- Market-cap skew penalty ---
        large = market_cap_data.get("large_cap", 0) if market_cap_data else 0
        small = market_cap_data.get("small_cap", 0) if market_cap_data else 0
        if large > 85:
            score -= 1.0
        elif large > 75:
            score -= 0.4
        if small > 40:
            score -= 0.8

        # --- AMC concentration penalty ---
        if funds:
            from collections import Counter
            amcs = Counter()
            for f in funds:
                # Extract AMC from scheme name (first word usually)
                name = f.get("scheme_name", "")
                amc = name.split()[0] if name else "Unknown"
                amcs[amc] += 1
            if amcs:
                most_common = amcs.most_common(1)[0]
                if most_common[1] >= 3 and most_common[1] / num_funds > 0.4:
                    score -= 0.8  # 40%+ funds from same AMC

        return round(max(1.0, min(10.0, score)), 1)

    @staticmethod
    def generate_overlap_warnings(overlap_data: list[dict]) -> list[str]:
        """Generate human-readable warnings for overlapping holdings.

        Args:
            overlap_data: Output of detect_overlap().

        Returns:
            List of warning strings.
        """
        warnings: list[str] = []
        for item in overlap_data:
            stock = item.get("stock", "Unknown")
            funds = item.get("funds", [])
            combined = item.get("combined_weight", 0)
            warnings.append(
                f"Stock {stock} is held by {len(funds)} funds "
                f"with {combined}% combined weight"
            )
        return warnings

    @staticmethod
    def calculate_correlation_matrix(funds: list[dict]) -> dict:
        """Calculate pairwise Pearson correlation of daily returns across funds.

        Args:
            funds: List of dicts with {scheme_name, historical_nav: [{date, nav}]}.

        Returns:
            Dict with matrix, high_correlation_pairs, low_correlation_pairs, assessment.
        """
        empty = {
            "matrix": {},
            "high_correlation_pairs": [],
            "low_correlation_pairs": [],
            "assessment": "Insufficient data for correlation analysis.",
        }

        if not funds or len(funds) < 2:
            empty["assessment"] = (
                "Correlation analysis requires at least 2 funds in your portfolio. "
                "Add more funds to see how they move together."
            ) if funds and len(funds) == 1 else empty["assessment"]
            return empty

        # Build date -> nav mapping for each fund
        fund_nav_maps: list[tuple[str, dict[str, float]]] = []
        for fund in funds:
            name = fund.get("scheme_name", "Unknown")
            nav_list = fund.get("historical_nav") or []
            if len(nav_list) < 2:
                continue
            nav_map = {}
            for entry in nav_list:
                date_key = str(entry.get("date", ""))
                nav_val = entry.get("nav")
                if date_key and nav_val is not None:
                    nav_map[date_key] = float(nav_val)
            if nav_map:
                fund_nav_maps.append((name, nav_map))

        if len(fund_nav_maps) < 2:
            return empty

        # Find common dates across all funds
        common_dates = set(fund_nav_maps[0][1].keys())
        for _, nav_map in fund_nav_maps[1:]:
            common_dates &= set(nav_map.keys())

        common_dates = sorted(common_dates)
        if len(common_dates) < 3:
            return empty

        # Build aligned NAV arrays and compute daily returns
        returns_map: dict[str, np.ndarray] = {}
        for name, nav_map in fund_nav_maps:
            navs = np.array([nav_map[d] for d in common_dates], dtype=float)
            # Daily returns: (nav[i] - nav[i-1]) / nav[i-1]
            with np.errstate(divide="ignore", invalid="ignore"):
                daily_ret = np.diff(navs) / navs[:-1]
            daily_ret = np.nan_to_num(daily_ret, nan=0.0, posinf=0.0, neginf=0.0)
            returns_map[name] = daily_ret

        fund_names = list(returns_map.keys())
        n = len(fund_names)
        returns_matrix = np.array([returns_map[name] for name in fund_names])

        # Compute correlation matrix
        corr = np.corrcoef(returns_matrix)
        corr = np.nan_to_num(corr, nan=0.0)

        matrix: dict[str, dict[str, float]] = {}
        high_pairs: list[dict] = []
        low_pairs: list[dict] = []

        for i in range(n):
            matrix[fund_names[i]] = {}
            for j in range(n):
                matrix[fund_names[i]][fund_names[j]] = round(float(corr[i][j]), 4)

        # Collect unique pairs
        for i in range(n):
            for j in range(i + 1, n):
                r = round(float(corr[i][j]), 4)
                pair = {"fund1": fund_names[i], "fund2": fund_names[j], "correlation": r}
                if r > 0.90:
                    high_pairs.append(pair)
                if r < 0.3:
                    low_pairs.append(pair)

        high_pairs.sort(key=lambda x: x["correlation"], reverse=True)
        low_pairs.sort(key=lambda x: x["correlation"])

        # Assessment
        if high_pairs:
            assessment = (
                f"{len(high_pairs)} fund pair(s) have high return correlation (>0.90). "
                "This is normal for funds in similar equity segments (e.g., mid-cap and small-cap move together daily). "
                "It only indicates redundancy if two funds are in the same category."
            )
        elif low_pairs:
            assessment = "Good diversification — most fund pairs have low correlation."
        else:
            assessment = "Moderate correlation across funds."

        return {
            "matrix": matrix,
            "high_correlation_pairs": high_pairs,
            "low_correlation_pairs": low_pairs,
            "assessment": assessment,
        }

    @staticmethod
    def calculate_effective_funds(correlation_matrix: dict) -> dict:
        """Calculate effective number of independent funds using eigenvalue decomposition.

        Args:
            correlation_matrix: The 'matrix' field from calculate_correlation_matrix output.

        Returns:
            Dict with actual_funds, effective_funds, diversification_efficiency, assessment.
        """
        matrix = correlation_matrix.get("matrix", {})
        fund_names = list(matrix.keys())
        n = len(fund_names)

        if n < 2:
            return {
                "actual_funds": n,
                "effective_funds": float(n),
                "diversification_efficiency": 100.0,
                "assessment": "Need at least 2 funds for diversification analysis.",
            }

        # Build numpy correlation matrix
        corr = np.zeros((n, n))
        for i, fi in enumerate(fund_names):
            for j, fj in enumerate(fund_names):
                corr[i][j] = matrix.get(fi, {}).get(fj, 1.0 if i == j else 0.0)

        # Eigenvalue decomposition
        eigenvalues = np.linalg.eigvalsh(corr)
        eigenvalues = np.maximum(eigenvalues, 0)  # clamp negative eigenvalues

        # Effective number of funds = (sum of eigenvalues)^2 / sum(eigenvalues^2)
        ev_sum = float(np.sum(eigenvalues))
        ev_sq_sum = float(np.sum(eigenvalues ** 2))

        if ev_sq_sum == 0:
            effective = float(n)
        else:
            effective = (ev_sum ** 2) / ev_sq_sum

        effective = round(effective, 1)
        efficiency = round((effective / n) * 100, 1)

        if efficiency >= 80:
            assessment = (
                f"You hold {n} funds with effective diversification of {effective} — "
                "excellent diversification efficiency."
            )
        elif efficiency >= 50:
            assessment = (
                f"You hold {n} funds but effective diversification is only {effective}. "
                "Some funds are redundant."
            )
        else:
            assessment = (
                f"You hold {n} funds but effective diversification is only {effective}. "
                "Many funds move together — consider consolidating."
            )

        return {
            "actual_funds": n,
            "effective_funds": effective,
            "diversification_efficiency": efficiency,
            "assessment": assessment,
        }

    @staticmethod
    def identify_redundant_funds(
        correlation_matrix: dict, funds: list[dict]
    ) -> list[dict]:
        """Find truly redundant fund pairs — same category AND high correlation (>0.9).

        Only flags funds as redundant if they share the same broad category.
        Cross-category pairs (e.g., mid-cap + small-cap) are NOT redundant
        even with high correlation — they move together daily but serve
        different strategic roles and have different long-term return profiles.

        Args:
            correlation_matrix: Output of calculate_correlation_matrix().
            funds: List of fund dicts with scheme_name and optional fields:
                   sharpe_ratio, expense_ratio, returns_1y, category.

        Returns:
            List of {fund_to_remove, fund_to_keep, correlation, reason}.
        """
        matrix = correlation_matrix.get("matrix", {})
        fund_names = list(matrix.keys())

        # Build a lookup for fund metrics by name
        fund_lookup: dict[str, dict] = {}
        for f in funds:
            name = f.get("scheme_name", "")
            if name:
                fund_lookup[name] = f

        def _broad_category(cat: str) -> str:
            """Normalize category to broad group for redundancy comparison."""
            cat = (cat or "").lower()
            if any(k in cat for k in ["large cap", "bluechip"]):
                if "mid" in cat:
                    return "large_mid"
                return "large"
            if "mid" in cat and "small" not in cat:
                return "mid"
            if "small" in cat:
                return "small"
            if "flexi" in cat or "multi cap" in cat:
                return "flexicap"
            if "elss" in cat or "tax" in cat:
                return "elss"
            if "index" in cat or "passive" in cat or "nifty" in cat or "sensex" in cat:
                return "index"
            if "value" in cat or "contra" in cat:
                return "value"
            if "sectoral" in cat or "thematic" in cat:
                return "sectoral"
            if "balanced" in cat or "hybrid" in cat:
                return "hybrid"
            if "liquid" in cat or "overnight" in cat or "money market" in cat:
                return "liquid"
            if "gilt" in cat or "government" in cat:
                return "gilt"
            if "gold" in cat:
                return "gold"
            if "silver" in cat:
                return "silver"
            if "international" in cat or "global" in cat or "foreign" in cat:
                return "international"
            if "debt" in cat or "bond" in cat or "duration" in cat or "credit" in cat:
                return "debt"
            return cat[:20] if cat else "unknown"

        redundant: list[dict] = []
        seen_pairs: set[tuple[str, str]] = set()

        for i, f1 in enumerate(fund_names):
            for j, f2 in enumerate(fund_names):
                if i >= j:
                    continue
                pair_key = (min(f1, f2), max(f1, f2))
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)

                r = matrix.get(f1, {}).get(f2, 0.0)
                if r <= 0.9:
                    continue

                info1 = fund_lookup.get(f1, {})
                info2 = fund_lookup.get(f2, {})

                # Only flag as redundant if same broad category
                cat1 = _broad_category(info1.get("category", ""))
                cat2 = _broad_category(info2.get("category", ""))
                if cat1 != cat2:
                    continue  # Different categories — high correlation is expected, not redundant

                # Score each fund: higher is better
                def _score(info: dict) -> tuple[float, float, float]:
                    sharpe = float(info.get("sharpe_ratio", 0) or 0)
                    expense = -float(info.get("expense_ratio", 0) or 0)  # lower is better
                    ret = float(info.get("returns_1y", 0) or 0)
                    return (sharpe, expense, ret)

                s1 = _score(info1)
                s2 = _score(info2)

                if s1 >= s2:
                    keeper, dropper = f1, f2
                else:
                    keeper, dropper = f2, f1

                # Build reason
                reasons = []
                sh1 = float(info1.get("sharpe_ratio", 0) or 0)
                sh2 = float(info2.get("sharpe_ratio", 0) or 0)
                if sh1 != sh2:
                    reasons.append(
                        f"Sharpe ratio: {fund_lookup.get(keeper, {}).get('sharpe_ratio', 'N/A')} "
                        f"vs {fund_lookup.get(dropper, {}).get('sharpe_ratio', 'N/A')}"
                    )
                er1 = float(info1.get("expense_ratio", 0) or 0)
                er2 = float(info2.get("expense_ratio", 0) or 0)
                if er1 != er2:
                    reasons.append(
                        f"Expense ratio: {fund_lookup.get(keeper, {}).get('expense_ratio', 'N/A')} "
                        f"vs {fund_lookup.get(dropper, {}).get('expense_ratio', 'N/A')}"
                    )

                reason = (
                    "; ".join(reasons) if reasons
                    else f"{keeper} is preferred based on available metrics"
                )

                redundant.append({
                    "fund_to_remove": dropper,
                    "fund_to_keep": keeper,
                    "correlation": round(r, 4),
                    "reason": reason,
                })

        redundant.sort(key=lambda x: x["correlation"], reverse=True)
        return redundant

    @staticmethod
    def suggest_diversifiers(
        portfolio_correlation: dict, available_categories: list[str]
    ) -> list[str]:
        """Suggest fund categories that would improve portfolio diversification.

        Args:
            portfolio_correlation: Output of calculate_correlation_matrix(). Used to
                detect existing high-correlation clusters.
            available_categories: All candidate fund categories.

        Returns:
            List of suggested category names.
        """
        if not available_categories:
            return []

        # Categories typically uncorrelated with each other, grouped by similarity
        diversifier_groups: dict[str, list[str]] = {
            "equity_large": ["large cap", "large & mid cap", "bluechip", "index"],
            "equity_mid": ["mid cap", "midcap"],
            "equity_small": ["small cap", "smallcap"],
            "equity_intl": ["international", "global", "overseas", "us equity",
                            "foreign"],
            "debt": ["debt", "bond", "gilt", "liquid", "money market",
                     "short duration", "medium duration", "long duration",
                     "corporate bond", "credit risk", "banking & psu",
                     "fixed income", "overnight"],
            "hybrid": ["hybrid", "balanced", "aggressive hybrid",
                       "conservative hybrid", "equity savings",
                       "dynamic asset allocation", "multi asset"],
            "gold": ["gold", "commodities", "commodity", "silver"],
            "sectoral": ["sectoral", "thematic", "pharma", "banking",
                         "technology", "infrastructure", "consumption"],
        }

        # Determine which groups the portfolio already covers
        high_pairs = portfolio_correlation.get("high_correlation_pairs", [])
        matrix = portfolio_correlation.get("matrix", {})
        existing_funds = list(matrix.keys()) if matrix else []

        existing_names_lower = [f.lower() for f in existing_funds]

        present_groups: set[str] = set()
        for group_key, keywords in diversifier_groups.items():
            for fund_name in existing_names_lower:
                if any(kw in fund_name for kw in keywords):
                    present_groups.add(group_key)
                    break

        # If no groups detected by name matching, assume equity_large as default
        if not present_groups and existing_funds:
            present_groups.add("equity_large")

        # Suggest categories from groups not present
        low_corr_groups = set(diversifier_groups.keys()) - present_groups
        # Prioritize: debt, gold/commodity, international, then small cap
        priority_order = [
            "debt", "gold", "equity_intl", "equity_small",
            "hybrid", "equity_mid", "sectoral",
        ]

        suggestions: list[str] = []
        for group in priority_order:
            if group not in low_corr_groups:
                continue
            # Find matching available categories
            keywords = diversifier_groups[group]
            for cat in available_categories:
                cat_lower = cat.lower()
                if any(kw in cat_lower for kw in keywords):
                    if cat not in suggestions:
                        suggestions.append(cat)

        # If no keyword match found, suggest category names directly from missing groups
        if not suggestions:
            for group in priority_order:
                if group in low_corr_groups:
                    for cat in available_categories:
                        if cat not in suggestions:
                            suggestions.append(cat)
                            break

        return suggestions

    @classmethod
    def analyze_portfolio(cls, funds: list[dict]) -> dict:
        """Run all portfolio analyses and return a consolidated report.

        Args:
            funds: List of fund dicts (must include fields used by individual methods).

        Returns:
            Dict with overlap, sector_concentration, market_cap_distribution,
            diversification_score, and warnings.
        """
        if not funds:
            return {
                "overlap": [],
                "sector_concentration": {"sectors": [], "warnings": []},
                "market_cap_distribution": {
                    "large_cap": 0.0,
                    "mid_cap": 0.0,
                    "small_cap": 0.0,
                    "classification": "Unknown",
                },
                "diversification_score": 1.0,
                "warnings": [],
            }

        overlap = cls.detect_overlap(funds)
        sector = cls.calculate_sector_concentration(funds)
        market_cap = cls.calculate_market_cap_distribution(funds)

        # Compute correlation first so it can inform diversification score
        correlation = None
        funds_with_nav = [
            f for f in funds
            if f.get("historical_nav") and len(f.get("historical_nav", [])) >= 2
        ]
        if len(funds_with_nav) >= 2:
            correlation = cls.calculate_correlation_matrix(funds_with_nav)

        score = cls.calculate_diversification_score(
            overlap, sector, market_cap, len(funds),
            correlation_data=correlation, funds=funds,
        )
        warnings = cls.generate_overlap_warnings(overlap) + sector.get("warnings", [])

        result: dict = {
            "overlap": overlap,
            "sector_concentration": sector,
            "market_cap_distribution": market_cap,
            "diversification_score": score,
            "warnings": warnings,
        }

        # Correlation analysis when historical_nav data is available
        if correlation is not None:
            result["correlation_analysis"] = correlation
            result["effective_funds"] = cls.calculate_effective_funds(correlation)
            result["redundant_funds"] = cls.identify_redundant_funds(correlation, funds)

            # Add correlation-based warnings
            for pair in correlation.get("high_correlation_pairs", []):
                warnings.append(
                    f"High correlation ({pair['correlation']:.2f}) between "
                    f"{pair['fund1']} and {pair['fund2']} — consider consolidating."
                )

        return result
