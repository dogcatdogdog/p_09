"""
LLM 输出校验中间件 — 公开 API。

Usage:
    from validation import validate
    result = validate(input_data)
"""

from validation.orchestrator import validate

__version__ = "0.1.0"
__all__ = ["validate"]
