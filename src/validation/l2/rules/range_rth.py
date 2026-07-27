"""H-PHY-001: 航程 + RTH 返航裕度校验。

规则:
  航线总长度 × (1 + RTH裕度) ≤ 设备最大航程 × 环境降额系数

  航程充足 → PASS
  航程不足 → HARD_FAIL
  恰好相等 → PASS（边界值容差 0.1m）

RTH 默认裕度: 25%（可配置）
环境降额: 温度、风速、海拔的综合系数
"""


def validate_range_rth(device, route, config=None):
    """校验航程是否满足 RTH 返航裕度要求。"""
    raise NotImplementedError("T-2.3 实现")
