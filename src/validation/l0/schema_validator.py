"""L0 Schema 合规校验 (FR-L0-02)。

检测场景:
  - 必填字段缺失
  - 字段类型错误
  - 枚举值非法
  - 输入规模超限（实体 > 20, 参数 > 50）
  - 重复字段检测
"""


def validate_schema(data: dict):
    """校验 JSON 结构是否符合 ValidationInput schema。"""
    raise NotImplementedError("T-1.2 实现")
