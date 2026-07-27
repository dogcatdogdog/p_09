"""
路由决策层 — 五级判决 + 置信度计算。

判决阈值:
  >= 0.85 → PASS
  0.70-0.85 → PASSED_WITH_WARNING
  0.50-0.69 → CLARIFY
  0.30-0.49 → ESCALATED
  < 0.30 或 HARD_FAIL → REJECTED
"""

from validation.decision.router import DecisionRouter

__all__ = ["DecisionRouter"]
