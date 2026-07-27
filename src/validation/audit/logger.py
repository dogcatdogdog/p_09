"""审计日志写入器 — 每次校验写入一条记录。"""


class AuditLogger:
    """审计日志器（Phase 2 实现）。

    MVP:
      - 写入 audit_log 表
      - prev_record_hash 填 64 个 '0'（占位，V2 启用链式哈希）
      - 记录规则耗时
    """
    pass
