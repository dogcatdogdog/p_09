"""L0 JSON 合法性校验 (FR-L0-01)。

检测场景:
  - 合法 JSON 字符串 → 解析成功，返回 dict
  - 已是 dict/list → 直接通过
  - 截断 JSON（max_tokens 导致 unexpected EOF）
  - Markdown 代码块包裹（```json ... ```）
  - 完全非法字符串

性能要求: < 2ms
"""

from __future__ import annotations

import json
import re
from typing import Any, Union

from validation.models.output import FailureMode, FieldValidation, Layer, Severity

# ============================================================================
# Markdown 代码块模式
# ============================================================================

_MD_FENCE_RE = re.compile(
    r"```(?:json|javascript|python|yaml|xml|text)?\s*\n(.*?)\n```",
    re.DOTALL | re.IGNORECASE,
)


def _strip_markdown_fence(text: str) -> str:
    """尝试剥离 Markdown 代码块包裹。

    支持格式:
      ```json\n{...}\n```
      ```\n{...}\n```

    Returns:
        剥离后的文本（如果是代码块）；否则返回原文本。
    """
    stripped = text.strip()
    m = _MD_FENCE_RE.match(stripped)
    if m:
        return m.group(1).strip()
    # 处理以 ``` 开头但末尾没有闭合 ``` 的情况（截断）
    if stripped.startswith("```") and not stripped.endswith("```"):
        inner = re.sub(r"^```(?:\w+)?\s*\n?", "", stripped, count=1)
        return inner.strip()
    return text


def validate_json(raw_input: Union[str, dict, list]) -> tuple[bool, list[FieldValidation], dict | None]:
    """解析并校验 JSON 合法性。

    Args:
        raw_input: 待解析的输入，可以是 JSON 字符串或已解析的 dict/list。

    Returns:
        (passed, failures, parsed_dict) 三元组:
          - passed: True 表示解析成功
          - failures: FieldValidation 列表（失败时非空）
          - parsed_dict: 解析后的 dict（成功时非 None）
    """
    failures: list[FieldValidation] = []

    # 已经是 dict → 直接通过
    if isinstance(raw_input, dict):
        return True, [], raw_input

    # 已经是 list → 无法作为 ValidationInput，但这是 JSON 层面的失败
    if isinstance(raw_input, list):
        failures.append(
            FieldValidation(
                passed=False,
                failure_mode=FailureMode.HARD_FAIL,
                confidence=0.0,
                rule_id="L0-JSON-001",
                rule_name="json_type_error",
                evidence="输入是 JSON 数组，期望 JSON 对象",
                layer=Layer.L0,
                severity=Severity.BLOCKER,
                field_path="$",
                original_value=f"list of {len(raw_input)} items",
            )
        )
        return False, failures, None

    # 非字符串 → 不可处理
    if not isinstance(raw_input, str):
        failures.append(
            FieldValidation(
                passed=False,
                failure_mode=FailureMode.HARD_FAIL,
                confidence=0.0,
                rule_id="L0-JSON-001",
                rule_name="json_invalid_type",
                evidence=f"输入类型错误: {type(raw_input).__name__}，期望 str 或 dict",
                layer=Layer.L0,
                severity=Severity.BLOCKER,
                field_path="$",
                original_value=str(raw_input)[:200],
            )
        )
        return False, failures, None

    # 剥离 markdown 代码块
    cleaned = _strip_markdown_fence(raw_input)
    had_fence = cleaned != raw_input.strip()

    # 尝试 JSON 解析
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        # 检查是否为截断（unexpected EOF 特征）
        is_truncated = "unexpected end" in str(exc).lower() or "unterminated" in str(exc).lower()
        rule_id = "L0-JSON-003" if is_truncated else "L0-JSON-002"
        rule_name = "json_truncated" if is_truncated else "json_parse_error"

        evidence_parts = [f"JSON 解析失败: {exc.msg}"]
        if is_truncated:
            evidence_parts.append("疑似 max_tokens 截断 (unexpected EOF)")
        if had_fence:
            evidence_parts.append("检测到 Markdown 代码块包裹")

        failures.append(
            FieldValidation(
                passed=False,
                failure_mode=FailureMode.HARD_FAIL,
                confidence=0.0,
                rule_id=rule_id,
                rule_name=rule_name,
                evidence="; ".join(evidence_parts),
                layer=Layer.L0,
                severity=Severity.BLOCKER,
                field_path="$",
                original_value=raw_input[:500],
            )
        )
        return False, failures, None

    # 解析结果必须是 dict
    if not isinstance(parsed, dict):
        failures.append(
            FieldValidation(
                passed=False,
                failure_mode=FailureMode.HARD_FAIL,
                confidence=0.0,
                rule_id="L0-JSON-001",
                rule_name="json_type_error",
                evidence=f"JSON 解析结果是 {type(parsed).__name__}，期望 dict",
                layer=Layer.L0,
                severity=Severity.BLOCKER,
                field_path="$",
                original_value=str(parsed)[:200],
            )
        )
        return False, failures, None

    # 如果剥离了 markdown 包裹，记录一个信息性警告（不阻断）
    if had_fence:
        # 这是一个信息性注释，不算失败。但如果只想严格模式，可以在此添加 WARNING。
        pass

    return True, [], parsed
