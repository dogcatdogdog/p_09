"""L1 虚假实体检测 (FR-L1-04)。

检测模式:
  - raw_mention 不在 raw_user_text 中 → 标记 UNGROUNDED_ENTITY
  - 编辑距离容差内的近似匹配
  - 关键实体高度可疑 → HARD_FAIL
"""


def detect_hallucination(entity_ref, raw_user_text: str):
    """检测 LLM 输出的实体是否在原始输入中无支撑。"""
    raise NotImplementedError("T-1.9 实现")
