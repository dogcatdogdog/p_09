"""
审计日志 — 基础写入（V2 启用 SHA-256 链式防篡改）。

MVP: 写入 audit_log 表，prev_record_hash 填 64 个 '0' 占位
"""

from validation.audit.logger import AuditLogger

__all__ = ["AuditLogger"]
