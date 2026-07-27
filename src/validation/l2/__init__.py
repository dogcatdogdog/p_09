"""
L2 约束校验层 — 跨参数组合约束，规则引擎 + 空间计算。

规则（按规则并行）:
  MVP (3 条):
    - H-PHY-001: 航程 + RTH 返航裕度
    - H-PHY-003: 载荷重量 vs 设备最大载荷
    - H-SPA-001: 禁飞区空间冲突

  Phase 1 (V1.1, +4 条):
    - H-PHY-005, H-REG-001, H-REG-003, H-RES-004

  Phase 2 (V2, +11 条): 完整 18 条规则

失败模式:
  - HARD_FAIL → ESCALATED
  - SOFT_FAIL → WARNING
"""

from validation.l2.orchestrator import L2Orchestrator

__all__ = ["L2Orchestrator"]
