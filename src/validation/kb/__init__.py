"""
KB 知识库 — SQLite 连接管理 + Schema + 种子数据 + Repository。

MVP 技术栈: SQLite + 进程内查询
完整版: PostgreSQL + PostGIS + pgvector
"""

from validation.kb.connection import get_connection
from validation.kb.repository import (
    EntityRepo,
    AliasRepo,
    RulesRepo,
    AuditRepo,
)

__all__ = [
    "get_connection",
    "EntityRepo",
    "AliasRepo",
    "RulesRepo",
    "AuditRepo",
]
