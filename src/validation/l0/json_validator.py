"""L0 JSON 合法性校验 (FR-L0-01)。

检测场景:
  - 合法 JSON → 解析成功
  - 截断 JSON（max_tokens 导致）
  - Markdown 代码块包裹（```json ... ```）
  - 完全非法字符串
"""


def validate_json(raw_text: str):
    """解析并校验 JSON 合法性。"""
    raise NotImplementedError("T-1.1 实现")
