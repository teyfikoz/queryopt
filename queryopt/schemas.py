from dataclasses import dataclass, field
from typing import List


@dataclass
class OptimizationTip:
    category: str
    message: str
    severity: str  # "critical", "warning", "info"


@dataclass
class QueryAnalysis:
    slow_risk: str  # "low", "medium", "high"
    n_plus_one: bool
    missing_index: bool
    estimated_cost: str
    tips: List[OptimizationTip]
    score: float
