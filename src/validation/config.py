"""配置管理 — YAML + 环境变量。

Usage:
    from validation.config import Config
    cfg = Config.from_yaml("config.yaml")
"""


class Config:
    """全局配置容器（占位）。"""

    # 超时
    hard_timeout_ms: int = 3000
    clarify_timeout_s: int = 60

    # 模糊匹配
    fuzzy_threshold: float = 0.6
    max_fuzzy_candidates: int = 3

    # RTH 默认裕度
    rth_default_margin: float = 0.25

    @classmethod
    def from_yaml(cls, path: str) -> "Config":
        raise NotImplementedError("Config.from_yaml() 将在 Phase 0 实现")
