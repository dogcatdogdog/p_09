"""KB Schema DDL — 19 张表完整建表语句。

基于 docs/kb-database-schema.sql。
DDL 通过 init_db(conn) 按顺序执行（处理 FK 依赖）。
"""


def init_db(conn) -> None:
    """在给定连接上按序执行 19 张表的 DDL。

    顺序考虑了外键依赖: 先参照表，后引用表。
    """
    raise NotImplementedError("T-0.4 实现")
