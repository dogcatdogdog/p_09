"""L1 实体存在性校验 (FR-L1-01)。

三级级联匹配:
  1. 精确匹配 (entity_id → KB)
  2. 别名匹配 (alias → canonical_id)
  3. 模糊匹配 (Levenshtein 编辑距离 → top-3 候选)

返回: MatchMethod + 置信度 + 候选列表
"""


def check_entity_existence(entity_ref, repo):
    """检查实体是否存在于 KB 中。"""
    raise NotImplementedError("T-1.5 实现")
