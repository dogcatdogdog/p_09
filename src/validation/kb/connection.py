"""SQLite 连接管理 — context manager + PRAGMA 自动配置。

自动执行: PRAGMA foreign_keys = ON
MVP: 单文件 SQLite
V2: 连接池 + 读写分离
"""

import sqlite3
from contextlib import contextmanager


@contextmanager
def get_connection(db_path: str = ":memory:"):
    """获取 SQLite 连接（context manager，自动关闭）。

    Args:
        db_path: 数据库路径。默认 ":memory:"（测试用）

    Yields:
        sqlite3.Connection with foreign_keys enabled
    """
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
