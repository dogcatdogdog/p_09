"""L0 注入检测 (FR-L0-03, 基础版)。

检测模式 (MVP):
  - 指令覆盖检测（"ignore previous instructions" 等）
  - 分隔符注入（"---", "===" 等特殊分隔符）
  - Token 重复 >= 50 次
  - 单字段 > 10000 字符
"""


def detect_injection(text: str):
    """检测 Prompt Injection 模式。"""
    raise NotImplementedError("T-1.3 实现")
