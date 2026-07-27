"""L1 实体可用性校验 (FR-L1-02)。

实体状态 → 失败模式:
  - active       → PASS
  - maintenance  → HARD_FAIL (不可用)
  - calibration  → SOFT_FAIL (可用但精度下降)
  - offline      → HARD_FAIL
  - retired      → HARD_FAIL
"""


def check_entity_availability(entity_id, repo):
    """检查实体是否处于可用状态。"""
    raise NotImplementedError("T-1.7 实现")
