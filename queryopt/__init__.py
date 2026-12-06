"""QueryOpt — SQL slow query risk estimator and index advisor."""
from .version import __version__
from .schemas import QueryAnalysis, OptimizationTip
from .analyzer import rule_analyze, extract_features
from .ml_model import SlowQueryModelLoader

__all__ = ["__version__", "QueryOptimizer", "SQLAnalyzer", "IndexAdvisor", "QueryAnalysis", "OptimizationTip"]


class SQLAnalyzer:
    """Extract features from SQL queries."""

    def analyze(self, sql: str) -> dict:
        return extract_features(sql)


class IndexAdvisor:
    """Suggest indexes based on query patterns."""

    def suggest(self, sql: str) -> list:
        import re
        suggestions = []
        # Extract full WHERE clause to handle AND/OR chains
        where_match = re.search(
            r"\bWHERE\b(.+?)(?:\bGROUP\s+BY\b|\bORDER\s+BY\b|\bLIMIT\b|\bHAVING\b|$)",
            sql, re.I | re.S
        )
        if where_match:
            where_clause = where_match.group(1)
            # Remove string literals before extracting column names
            where_clause = re.sub(r"'[^']*'|\"[^\"]*\"", "", where_clause)
            where_cols = re.findall(r"\b(\w+)\s*(?:=|>|<|>=|<=|LIKE|IN|IS)\s*", where_clause, re.I)
            for col in where_cols:
                if col.upper() not in ("AND", "OR", "NOT", "NULL", "IS"):
                    suggestions.append(f"CREATE INDEX idx_{col} ON <table>({col})")
        join_cols = re.findall(r"\bON\s+\w+\.(\w+)\s*=", sql, re.I)
        for col in join_cols:
            suggestions.append(f"CREATE INDEX idx_{col}_join ON <table>({col})")
        return list(dict.fromkeys(suggestions))


class QueryOptimizer:
    """Main interface: analyze SQL queries for performance issues."""

    def __init__(self, use_ml: bool = True):
        self._loader = SlowQueryModelLoader() if use_ml else None
        self._advisor = IndexAdvisor()
        self._use_ml = use_ml

    def analyze(self, sql: str) -> dict:
        rule_result = rule_analyze(sql)
        features = extract_features(sql)

        ml_risk = None
        if self._use_ml and self._loader is not None:
            ml_result = self._loader.predict(features)
            ml_risk = ml_result.get("slow_risk", rule_result.slow_risk)

        slow_risk = ml_risk or rule_result.slow_risk
        index_suggestions = self._advisor.suggest(sql)

        return {
            "slow_risk": slow_risk,
            "n_plus_one": rule_result.n_plus_one,
            "missing_index": rule_result.missing_index,
            "estimated_cost": rule_result.estimated_cost,
            "tips": [{"category": t.category, "message": t.message, "severity": t.severity}
                     for t in rule_result.tips],
            "index_suggestions": index_suggestions,
            "features": features,
        }

    def is_risky(self, sql: str) -> bool:
        return self.analyze(sql)["slow_risk"] in ("medium", "high")
