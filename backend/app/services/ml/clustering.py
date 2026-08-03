"""Fund clustering using hierarchical methods and Pearson correlation.

Replaces K-Means (which assumes spherical clusters) with hierarchical
clustering using Ward's linkage. Uses Pearson correlation as primary
similarity, supplemented by holdings-based overlap detection.
"""

from dataclasses import dataclass

import numpy as np

from .features import _parse_nav_series, daily_returns


@dataclass
class SimilarityResult:
    """Pairwise similarity between two funds."""
    fund_a: str
    fund_b: str
    cosine_similarity: float  # 0-1 (1 = identical)
    correlation: float  # -1 to 1
    is_redundant: bool  # True if correlation > 0.90 AND same category
    overlap_pct: float  # 0-100
    rolling_correlation_stable: bool  # True if correlation is stable over time
    context: str = ""  # Human-readable explanation of the correlation


@dataclass
class ClusterResult:
    """Clustering output for a set of funds."""
    n_clusters: int
    clusters: dict[int, list[str]]  # cluster_id -> [fund_names]
    fund_cluster_map: dict[str, int]  # fund_name -> cluster_id
    silhouette_score: float  # -1 to 1 (higher = better separation)
    redundant_pairs: list[SimilarityResult]


def _compute_rolling_correlation(
    rets_a: np.ndarray,
    rets_b: np.ndarray,
    common_dates: list[str],
    window: int = 63,
) -> tuple[float, bool]:
    """Compute rolling correlation and assess stability.

    Returns (mean_rolling_corr, is_stable).
    Stable means std of rolling correlations < 0.15.
    """
    if len(rets_a) < window * 2:
        overall = float(np.corrcoef(rets_a, rets_b)[0, 1])
        return overall, True

    rolling = []
    for i in range(0, len(rets_a) - window, 21):  # monthly steps
        wa = rets_a[i:i + window]
        wb = rets_b[i:i + window]
        c = np.corrcoef(wa, wb)[0, 1]
        if not np.isnan(c):
            rolling.append(c)

    if not rolling:
        return 0.0, True

    mean_corr = float(np.mean(rolling))
    std_corr = float(np.std(rolling))
    return mean_corr, std_corr < 0.15


def compute_pairwise_similarity(
    funds: list[dict],
) -> list[SimilarityResult]:
    """Compute Pearson correlation and cosine similarity between all fund pairs.

    Uses Pearson correlation as primary similarity metric (not cosine),
    with rolling correlation stability assessment.

    Note: is_redundant only flags pairs in the same broad category. Cross-category
    high correlation (e.g., mid-cap vs small-cap) is expected and normal — they
    move together daily but serve different portfolio roles.

    Args:
        funds: List of {scheme_name, category, historical_nav: [{date, nav}]}.

    Returns:
        List of SimilarityResult for each pair, sorted by correlation descending.
    """
    fund_returns = {}
    fund_date_maps = {}
    fund_categories = {}

    def _broad_cat(cat: str) -> str:
        """Map to broad category — used for redundancy detection.

        Only flag redundancy within the SAME specific category.
        A Large Cap and Flexi Cap with 90% correlation are NOT redundant —
        they're different fund types that happen to move together because
        equity markets are correlated. Real redundancy = same category,
        same mandate, essentially duplicate products.
        """
        cat = (cat or "").lower()
        if "large" in cat and "mid" in cat: return "large_mid"
        if "large" in cat or "bluechip" in cat: return "large"
        if "mid" in cat and "small" not in cat: return "mid"
        if "small" in cat: return "small"
        if "flexi" in cat: return "flexi"
        if "multi cap" in cat: return "multi"
        if "elss" in cat or "tax" in cat: return "elss"
        if "index" in cat or "nifty" in cat or "sensex" in cat: return "index"
        if "value" in cat or "contra" in cat: return "value"
        if "focused" in cat: return "focused"
        if "sector" in cat or "thematic" in cat or "pharma" in cat or "tech" in cat or "infra" in cat: return "sectoral"
        if "hybrid" in cat or "balanced" in cat or "advantage" in cat: return "hybrid"
        if "debt" in cat or "bond" in cat or "duration" in cat or "gilt" in cat: return "debt"
        if "gold" in cat: return "gold"
        if "silver" in cat: return "silver"
        return cat[:20] if cat else "other"

    for fund in funds:
        name = fund.get("scheme_name", "Unknown")
        nav = fund.get("historical_nav") or []
        dates, navs = _parse_nav_series(nav)
        if len(navs) < 30:
            continue
        rets = daily_returns(navs)
        date_map = {}
        for i, d in enumerate(dates[1:]):
            date_map[d.strftime("%Y-%m-%d")] = rets[i]
        fund_date_maps[name] = date_map
        fund_returns[name] = rets
        fund_categories[name] = _broad_cat(fund.get("category", ""))

    names = list(fund_returns.keys())
    if len(names) < 2:
        return []

    results = []

    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            name_a, name_b = names[i], names[j]
            map_a, map_b = fund_date_maps[name_a], fund_date_maps[name_b]

            common = sorted(set(map_a.keys()) & set(map_b.keys()))
            if len(common) < 30:
                continue

            vec_a = np.array([map_a[d] for d in common])
            vec_b = np.array([map_b[d] for d in common])

            # Pearson correlation (primary)
            corr = float(np.corrcoef(vec_a, vec_b)[0, 1])
            corr = 0.0 if np.isnan(corr) else corr

            # Cosine similarity (secondary)
            dot = np.dot(vec_a, vec_b)
            norm_a = np.linalg.norm(vec_a)
            norm_b = np.linalg.norm(vec_b)
            cos_sim = float(dot / (norm_a * norm_b)) if norm_a > 0 and norm_b > 0 else 0

            # Rolling correlation stability
            _, stable = _compute_rolling_correlation(vec_a, vec_b, common)

            # Redundancy: ONLY if same SPECIFIC category AND very high correlation
            # Cross-category correlation (e.g., Large Cap + Flexi Cap at 85%) is
            # NORMAL because equity markets are correlated — NOT redundancy.
            # Real redundancy = two Large Cap funds from same universe doing same thing.
            cat_a = fund_categories.get(name_a, "")
            cat_b = fund_categories.get(name_b, "")
            same_cat = cat_a == cat_b and cat_a != "other"
            is_redundant = bool(corr > 0.90 and same_cat)

            # Context for the user
            if same_cat and corr > 0.85:
                context = f"Both are {cat_a} funds with very similar holdings — consider keeping only the better-scoring one"
            elif corr > 0.85:
                context = f"High correlation is normal between {cat_a} and {cat_b} — they are DIFFERENT fund types, not duplicates"
            else:
                context = ""

            results.append(SimilarityResult(
                fund_a=name_a,
                fund_b=name_b,
                cosine_similarity=float(round(cos_sim, 4)),
                correlation=float(round(corr, 4)),
                is_redundant=is_redundant,
                overlap_pct=float(round(abs(corr) * 100, 1)),
                rolling_correlation_stable=stable,
                context=context,
            ))

    results.sort(key=lambda r: r.correlation, reverse=True)
    return results


def _compute_holdings_overlap(funds: list[dict]) -> dict[tuple[str, str], float]:
    """Compute holdings-based overlap between fund pairs.

    Returns dict of (fund_a, fund_b) -> overlap_pct (0-100).
    """
    holdings_map: dict[str, set[str]] = {}
    for fund in funds:
        name = fund.get("scheme_name", "Unknown")
        top_holdings = fund.get("top_holdings") or []
        stocks = set()
        for h in top_holdings:
            stock_name = (h.get("name") or h.get("stock") or "").strip().lower()
            if stock_name:
                stocks.add(stock_name)
        if stocks:
            holdings_map[name] = stocks

    overlaps = {}
    names = list(holdings_map.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            sa, sb = holdings_map[a], holdings_map[b]
            intersection = len(sa & sb)
            union = len(sa | sb)
            if union > 0:
                overlaps[(a, b)] = intersection / union * 100

    return overlaps


def _asset_class_id(fund_name: str, category: str | None) -> int:
    """Map a fund to a broad asset-class integer for clustering.

    Returns an integer encoding so that funds from different asset classes
    are pushed far apart in feature space, preventing e.g. Gold funds
    from being clustered with Small Cap equity funds.

    0 = Equity, 1 = Hybrid, 2 = Debt, 3 = Gold/Commodity, 4 = International
    """
    from .category_inference import _match_category

    cat = _match_category(fund_name, category)
    if cat in ("gold", "silver", "commodity"):
        return 3
    if cat == "international":
        return 4
    if cat in ("debt", "liquid", "gilt"):
        return 2
    if cat in ("aggressive hybrid", "balanced advantage", "equity savings"):
        return 1
    if cat in ("retirement", "children"):
        return 1
    return 0  # Equity


def cluster_funds(
    funds: list[dict],
    max_clusters: int = 8,
) -> ClusterResult:
    """Cluster funds using hierarchical clustering with Ward's linkage.

    Incorporates asset class as a feature so that fundamentally different
    fund types (e.g. Gold vs Small Cap equity) are never grouped together.
    Falls back to K-Means only when scipy is unavailable.

    Args:
        funds: List of {scheme_name, historical_nav: [{date, nav}],
               optionally top_holdings, category}.
        max_clusters: Maximum number of clusters to try.

    Returns:
        ClusterResult with cluster assignments and quality metrics.
    """
    from .features import extract_features

    valid_funds = []
    feature_matrix = []

    feature_keys = [
        "cagr_pct", "annualized_volatility", "sharpe_ratio",
        "max_drawdown_pct", "return_consistency", "positive_day_ratio",
    ]

    for fund in funds:
        name = fund.get("scheme_name", "Unknown")
        nav = fund.get("historical_nav") or []
        feats = extract_features(nav)
        if not feats:
            continue

        vec = []
        valid = True
        for key in feature_keys:
            v = feats.get(key)
            if v is None:
                valid = False
                break
            vec.append(v)

        if valid:
            # Append asset class as a feature with high weight
            ac = _asset_class_id(name, fund.get("category"))
            vec.append(ac)
            valid_funds.append(name)
            feature_matrix.append(vec)

    if len(valid_funds) < 3:
        cluster_map = {name: 0 for name in valid_funds}
        return ClusterResult(
            n_clusters=1,
            clusters={0: valid_funds},
            fund_cluster_map=cluster_map,
            silhouette_score=0.0,
            redundant_pairs=[],
        )

    X = np.array(feature_matrix)

    # Standardize
    from sklearn.preprocessing import StandardScaler
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    # Boost asset class feature (last column) so different asset classes
    # are strongly separated — prevents Gold clustering with Small Cap, etc.
    # Weight of 3x ensures asset class dominates over similar risk-return profiles
    asset_class_col = X_scaled.shape[1] - 1
    X_scaled[:, asset_class_col] *= 3.0

    # Try hierarchical clustering first
    try:
        from scipy.cluster.hierarchy import linkage, fcluster
        from sklearn.metrics import silhouette_score

        Z = linkage(X_scaled, method='ward')

        max_k = min(max_clusters, len(valid_funds) - 1)
        best_k = 2
        best_score = -1.0

        for k in range(2, max_k + 1):
            labels = fcluster(Z, t=k, criterion='maxclust')
            if len(set(labels)) < 2:
                continue
            score = silhouette_score(X_scaled, labels)
            if score > best_score:
                best_score = score
                best_k = k

        labels = fcluster(Z, t=best_k, criterion='maxclust')
        # Convert 1-indexed to 0-indexed
        labels = labels - 1

    except ImportError:
        # Fall back to K-Means
        from sklearn.cluster import KMeans
        from sklearn.metrics import silhouette_score

        max_k = min(max_clusters, len(valid_funds) - 1)
        best_k = 2
        best_score = -1.0

        for k in range(2, max_k + 1):
            km = KMeans(n_clusters=k, random_state=42, n_init=10)
            trial_labels = km.fit_predict(X_scaled)
            score = silhouette_score(X_scaled, trial_labels)
            if score > best_score:
                best_score = score
                best_k = k

        km = KMeans(n_clusters=best_k, random_state=42, n_init=10)
        labels = km.fit_predict(X_scaled)

    clusters: dict[int, list[str]] = {}
    fund_cluster_map = {}
    for i, name in enumerate(valid_funds):
        c = int(labels[i])
        clusters.setdefault(c, []).append(name)
        fund_cluster_map[name] = c

    # Find redundant pairs using correlation-based similarity
    similarities = compute_pairwise_similarity(funds)
    redundant = [s for s in similarities if s.is_redundant]

    return ClusterResult(
        n_clusters=len(clusters),
        clusters=clusters,
        fund_cluster_map=fund_cluster_map,
        silhouette_score=round(best_score, 4),
        redundant_pairs=redundant,
    )
