"""
L2 规则实现 — 每条规则一个文件。

MVP (3 条):
  - range_rth.py:      H-PHY-001 航程 + RTH 返航裕度
  - payload_weight.py: H-PHY-003 载荷重量 vs 设备最大载荷
  - no_fly_zone.py:    H-SPA-001 禁飞区空间冲突检测
"""

from validation.l2.rules.range_rth import validate_range_rth
from validation.l2.rules.payload_weight import validate_payload_weight
from validation.l2.rules.no_fly_zone import validate_no_fly_zone

__all__ = [
    "validate_range_rth",
    "validate_payload_weight",
    "validate_no_fly_zone",
]
