"""L2 规则引擎框架。

核心组件:
  - @register_rule 装饰器: 注册规则函数
  - RuleRegistry: 按 entity_types 筛选 + 按 priority 排序
  - 超时捕获: 单规则超时 → SKIPPED（不阻塞其他规则）
  - RuleTrace 汇总: 每条规则的完整执行轨迹
"""


def register_rule(rule_id: str, entity_types: list[str], priority: int = 50):
    """装饰器: 将函数注册为 L2 校验规则。

    Args:
        rule_id: 规则 ID，如 "H-PHY-001"
        entity_types: 适用的实体类型列表
        priority: 优先级 (0-100)，数值越大越先执行
    """
    def decorator(func):
        # TODO: Phase 2 T-2.2 实现注册逻辑
        return func
    return decorator


class RuleRegistry:
    """规则注册表（Phase 2 实现）。"""
    pass
