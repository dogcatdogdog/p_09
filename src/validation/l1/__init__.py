"""
L1 事实校验层 — KB 查询 + 字符串匹配，有确定性答案。

校验器（按实体并行）:
  - 实体存在性: 精确匹配 → 别名匹配 → 模糊匹配 (FR-L1-01)
  - 实体可用性 (FR-L1-02)
  - 值域越界检测 (FR-L1-03)
  - 虚假实体检测 (FR-L1-04)

失败模式:
  - HARD_FAIL（关键实体不存在/值域越界）→ REJECT（短路）
  - SOFT_FAIL（模糊匹配/非关键实体缺失）→ 降置信度 + 继续
"""

from validation.l1.orchestrator import L1Orchestrator

__all__ = ["L1Orchestrator"]
