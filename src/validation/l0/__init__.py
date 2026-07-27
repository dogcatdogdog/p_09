"""
L0 形态校验层 — 纯形式逻辑，不进外部系统。

校验器（串行，短路）:
  - JSON 合法性校验 (FR-L0-01)
  - Schema 合规校验 (FR-L0-02)
  - 注入检测 (FR-L0-03, 基础版)
"""

from validation.l0.orchestrator import L0Orchestrator

__all__ = ["L0Orchestrator"]
