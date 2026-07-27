"""L1 模糊匹配 — Levenshtein 编辑距离。

MatchMethod: FUZZY
算法: python-Levenshtein 库
功能:
  - 编辑距离计算 + 归一化得分
  - top-N 候选排序（默认 top-3）
  - 动态阈值过滤（基于字符串长度）
  - 容差公式: threshold = 1.0 - max(0.05, 0.02 * min(len(a), len(b)))
"""


def fuzzy_match_entities(query: str, candidates: list[str], top_n: int = 3):
    """模糊匹配实体名称，返回 top-N 候选列表（按编辑距离得分降序）。"""
    raise NotImplementedError("T-1.6 实现")
