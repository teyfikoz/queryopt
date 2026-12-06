"""SQL query analyzer — rule-based extraction of features and tips."""
from __future__ import annotations
import re
from .schemas import QueryAnalysis, OptimizationTip


def _count_joins(sql: str) -> int:
    return len(re.findall(r"\bJOIN\b", sql, re.I))


_SQL_KEYWORDS = frozenset({
    "SELECT", "FROM", "WHERE", "JOIN", "INNER", "LEFT", "RIGHT", "OUTER", "FULL",
    "CROSS", "ON", "AND", "OR", "NOT", "IN", "IS", "NULL", "AS", "DISTINCT",
    "GROUP", "BY", "ORDER", "HAVING", "LIMIT", "OFFSET", "UNION", "EXCEPT",
    "INTERSECT", "INSERT", "UPDATE", "DELETE", "SET", "VALUES", "INTO",
    "CREATE", "DROP", "ALTER", "INDEX", "TABLE", "VIEW", "WITH", "CASE",
    "WHEN", "THEN", "ELSE", "END", "EXISTS", "ALL", "ANY", "BETWEEN", "LIKE",
    "ASC", "DESC", "TOP", "FETCH", "NEXT", "ROWS", "ONLY",
})


def _count_tables(sql: str) -> int:
    from_matches = re.findall(r"\bFROM\b\s+([\w.,\s]+?)(?:\bWHERE\b|\bJOIN\b|\bGROUP\b|\bORDER\b|$)", sql, re.I)
    join_matches = re.findall(r"\bJOIN\b\s+(\w+)", sql, re.I)
    tables = set()
    for m in from_matches:
        for t in re.split(r"[,\s]+", m.strip()):
            t = t.strip().rstrip(",")
            if t and re.match(r"^\w+$", t) and t.upper() not in _SQL_KEYWORDS:
                tables.add(t)
    for t in join_matches:
        if t.upper() not in _SQL_KEYWORDS:
            tables.add(t)
    return max(1, len(tables))


def _has_select_star(sql: str) -> bool:
    return bool(re.search(r"SELECT\s+\*", sql, re.I))


def _subquery_depth(sql: str) -> int:
    max_depth = depth = 0
    for ch in sql:
        if ch == "(":
            depth += 1
            max_depth = max(max_depth, depth)
        elif ch == ")":
            depth = max(0, depth - 1)
    return max_depth


def _where_complexity(sql: str) -> int:
    where_match = re.search(r"\bWHERE\b(.+?)(?:\bGROUP\b|\bORDER\b|\bHAVING\b|\bLIMIT\b|$)", sql, re.I | re.S)
    if not where_match:
        return 0
    where_clause = where_match.group(1)
    return len(re.findall(r"\bAND\b|\bOR\b", where_clause, re.I)) + 1


def _has_no_index_hint(sql: str) -> bool:
    return bool(re.search(r"LIKE\s+'%|function\(.*column|LOWER\(|UPPER\(", sql, re.I))


def _group_by_count(sql: str) -> int:
    gb_match = re.search(r"\bGROUP\s+BY\b(.+?)(?:\bHAVING\b|\bORDER\b|\bLIMIT\b|$)", sql, re.I | re.S)
    if not gb_match:
        return 0
    return len(re.split(r",", gb_match.group(1)))


def extract_features(sql: str) -> dict:
    sql = sql.strip()
    return {
        "query_length": len(sql),
        "table_count": _count_tables(sql),
        "join_count": _count_joins(sql),
        "has_select_star": int(_has_select_star(sql)),
        "subquery_depth": _subquery_depth(sql),
        "where_complexity": _where_complexity(sql),
        "group_by_count": _group_by_count(sql),
        "has_no_index_hint": int(_has_no_index_hint(sql)),
    }


def rule_analyze(sql: str) -> QueryAnalysis:
    f = extract_features(sql)
    tips = []
    score = 0.0

    if f["has_select_star"]:
        tips.append(OptimizationTip("performance", "Avoid SELECT * — specify columns explicitly", "warning"))
        score += 0.15

    if f["join_count"] >= 4:
        tips.append(OptimizationTip("complexity", f"{f['join_count']} JOINs detected — consider denormalization or materialized view", "critical"))
        score += 0.3
    elif f["join_count"] >= 2:
        score += 0.1

    if f["subquery_depth"] >= 3:
        tips.append(OptimizationTip("complexity", "Deep nesting detected — consider CTEs for readability and performance", "warning"))
        score += 0.2

    if f["has_no_index_hint"]:
        tips.append(OptimizationTip("index", "Function call or LIKE '%...' prevents index use", "critical"))
        score += 0.25

    if f["table_count"] >= 5:
        score += 0.2

    if f["query_length"] > 2000:
        tips.append(OptimizationTip("complexity", "Very long query — split into CTEs or views", "info"))
        score += 0.1

    n_plus_one = f["join_count"] == 0 and f["table_count"] == 1 and "WHERE" in sql.upper() and f["query_length"] < 200
    missing_index = bool(f["has_no_index_hint"] or (f["where_complexity"] >= 3 and f["join_count"] >= 2))

    if n_plus_one:
        tips.append(OptimizationTip("n+1", "Possible N+1 pattern — consider bulk fetch or JOIN", "critical"))
        score += 0.3

    score = min(1.0, score)
    if score >= 0.6:
        slow_risk = "high"
        cost = "expensive (>100ms)"
    elif score >= 0.3:
        slow_risk = "medium"
        cost = "moderate (10-100ms)"
    else:
        slow_risk = "low"
        cost = "fast (<10ms)"

    if not tips:
        tips.append(OptimizationTip("info", "Query looks well-structured", "info"))

    return QueryAnalysis(
        slow_risk=slow_risk,
        n_plus_one=n_plus_one,
        missing_index=missing_index,
        estimated_cost=cost,
        tips=tips,
        score=round(score, 3),
    )
