"""H-SPA-001: 禁飞区空间冲突检测。

规则:
  航线任何航点 (lat, lon) 位于禁飞区多边形内 → HARD_FAIL

算法:
  1. bbox 预筛选（快速排除不相交的禁飞区）
  2. shapely 点-多边形相交检测（精确判断）
  3. 多航点 / 多禁飞区批量检测
"""


def validate_no_fly_zone(waypoints: list, no_fly_zones: list):
    """检测航线是否穿越禁飞区。"""
    raise NotImplementedError("T-2.5 实现")
