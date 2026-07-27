"""CLARIFY 反问生成 — 单次反问（不含轮次/超时管理）。

反问类型:
  - AMBIGUOUS_ENTITY:     实体消歧（"R-3 还是 R-7?"）
  - MISSING_CRITICAL:     缺失关键参数（"请提供飞行高度"）
  - CONFLICTING_CONSTRAINT: 约束冲突（"A 和 B 互斥，请选择"）
  - VALUE_RANGE_AMBIGUOUS: 值域模糊（"高度 100-120，请确认具体值"）

设计: 双模友好 — natural_language 供 TTS, options 供 UI 渲染
"""


def generate_clarification(ambiguous_slot: str, candidates: list, context: dict):
    """生成 CLARIFY 反问文本 + 候选选项。"""
    raise NotImplementedError("T-2.8 实现")
