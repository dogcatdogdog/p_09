"""KB 种子数据 — MVP 最小数据集。

种子数据:
  - 设备 × 4 (DJI-M300-01, DJI-M300-02, DJI-M30-01, DJI-Mavic3-01)
  - 航线 × 3 (ROUTE-R3, ROUTE-R7, ROUTE-R12)
  - 机场 × 2
  - 禁飞区 × 2
  - 人员 × 3
  - 别名映射 × N（每个设备/航线 2-4 个别名）
  - 规则定义 × 3（H-PHY-001, H-PHY-003, H-SPA-001）
"""


def seed_data(conn) -> None:
    """向已创建的表插入 MVP 种子数据。"""
    raise NotImplementedError("T-0.4 实现")
