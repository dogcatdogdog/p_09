"""L1 值域越界检测 (FR-L1-03)。

检测类型:
  - 数值越界（altitude > 120m AGL, speed > 15m/s）
  - 坐标非法（lat ∉ [-90, 90], lon ∉ [-180, 180]）
  - 时间格式错误（非 ISO 8601）
  - 超远期任务（> 365 天后）
"""


def check_value_range(param_name: str, value, param_schema):
    """校验单个参数值是否在合法范围内。"""
    raise NotImplementedError("T-1.8 实现")
