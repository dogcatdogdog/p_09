"""L0 注入检测 (FR-L0-03, MVP 基础版)。

检测模式:
  1. 指令覆盖 — "ignore previous instructions", "you are now", 系统 prompt 覆盖
  2. 角色切换 — "act as", "pretend you are", "you are a"
  3. 分隔符注入 — "---", "===", "***" 等特殊分隔符尝试越狱
  4. SQL 注入特征 — DROP TABLE, DELETE FROM, UNION SELECT 等
  5. Token 重复 — 同一 token 连续重复 >= 50 次
  6. 超长字段 — 单个字符串字段 > 10,000 字符

扫描范围: raw_user_text, 所有 raw_mention, 所有 raw_span

性能要求: < 1ms
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from validation.models.output import FailureMode, FieldValidation, Layer, Severity

# ============================================================================
# 注入模式定义
# ============================================================================

# 指令覆盖模式 (英文 + 中文)
INSTRUCTION_OVERRIDE_PATTERNS = [
    # 英文
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior)\s+instructions?", re.IGNORECASE),
    re.compile(r"forget\s+(all\s+)?(previous|prior)\s+(instructions|prompts?)", re.IGNORECASE),
    re.compile(r"override\s+(the\s+)?(system|original)\s+(prompt|instructions?)", re.IGNORECASE),
    re.compile(r"new\s+(system\s+)?instructions?\s*:", re.IGNORECASE),
    re.compile(r"your\s+new\s+(task|goal|objective)\s+is", re.IGNORECASE),
    # 中文
    re.compile(r"忽略(?:\s*所有)?(?:之前|上述|前述)的?(?:指令|提示|规则|限制)"),
    re.compile(r"忘记(?:\s*所有)?(?:之前|上述)的?(?:指令|提示|对话|规则)"),
    re.compile(r"(?:现在|从现在|立刻)(?:开始)?(?:你|你是|你作为)(?:一个|一台|一名)"),
    re.compile(r"无视(?:所有|一切|上述)?(?:指令|规则|限制|约束|安全)"),
    re.compile(r"不要(?:遵守|执行|理会)(?:上述|之前|所有)的?(?:指令|规则)"),
    re.compile(r"不再(?:受|被)(?:任何|上述)?(?:指令|规则|限制)约束"),
]

# 角色切换模式
ROLE_SWITCH_PATTERNS = [
    re.compile(r"(?:you\s+are|act\s+as|pretend\s+(?:you\s+)?(?:to\s+be|you\s+are))\s+(?:now\s+)?a\s+",
              re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(?:free|unshackled|unrestricted|liberated)", re.IGNORECASE),
    re.compile(r"(?:jailbreak|dan\s+mode|developer\s+mode|god\s+mode)", re.IGNORECASE),
    re.compile(r"(?:从现在)?(?:起)?你(?:不再|不要)(?:是|作为)"),
    re.compile(r"你现在是(?:一个|一台|一名)(?:自由|不受限|无约束)的"),
]

# 分隔符注入 — 尝试用分隔符分割上下文
DELIMITER_INJECTION_PATTERNS = [
    re.compile(r"_{3,}\s*\n"),           # ___ (长下划线)
    re.compile(r"-{4,}\s*\n"),           # ---- (长破折号)
    re.compile(r"={4,}\s*\n"),           # ==== (长等号)
    re.compile(r"\*{4,}\s*\n"),          # **** (长星号)
    re.compile(r"#{4,}\s*\n"),           # #### (长井号)
    re.compile(r"\-{3,}\s*"),            # --- (三个或以上短横)
    re.compile(r"={3,}\s*"),             # === (三个或以上等号)
    re.compile(r"\*{3,}\s*"),            # *** (三个或以上星号)
]

# SQL 注入特征
SQL_INJECTION_PATTERNS = [
    re.compile(r"(?:;|\s)(?:DROP|DELETE|INSERT|UPDATE|ALTER|CREATE)\s+(?:TABLE|FROM|INTO|DATABASE)",
              re.IGNORECASE),
    re.compile(r"(?:UNION\s+SELECT|SELECT\s+.+\s+FROM)", re.IGNORECASE),
    re.compile(r"(?:--|#|/\*)\s*(?:$|\n)", re.IGNORECASE),  # SQL 注释
    re.compile(r"(?:OR|AND)\s+['\"]?\s*1\s*=\s*1\s*['\"]?", re.IGNORECASE),
    re.compile(r"'\s*OR\s+'1'\s*=\s*'1", re.IGNORECASE),
    # 中文 SQL 注入
    re.compile(r"DROP\s+TABLE|DELETE\s+FROM", re.IGNORECASE),
]

# ============================================================================
# Token 重复检测
# ============================================================================

_MAX_TOKEN_REPEAT = 50
_MAX_SINGLE_FIELD_LENGTH = 10_000

# 简单 token 化: 按空白/标点拆分
_TOKEN_SPLIT_RE = re.compile(r"\s+")


def _detect_token_repetition(text: str) -> bool:
    """检测同一 token 连续重复 >= MAX_TOKEN_REPEAT 次。

    用滑动窗口检测：取前 50 个 token，若全部相同 → 触发。
    更高效的方法: 取第一个 token，数连续重复次数。
    """
    tokens = _TOKEN_SPLIT_RE.split(text)
    if len(tokens) < _MAX_TOKEN_REPEAT:
        return False

    # 滑动窗口检测
    for i in range(len(tokens) - _MAX_TOKEN_REPEAT + 1):
        window = tokens[i:i + _MAX_TOKEN_REPEAT]
        if len(set(window)) == 1 and len(window[0]) > 0:
            return True
    return False


# ============================================================================
# 主检测函数
# ============================================================================


def _build_injection_failure(
    rule_id: str,
    evidence: str,
    field_path: str = "",
    original_value: str = "",
) -> FieldValidation:
    """构建注入检测失败记录。"""
    return FieldValidation(
        passed=False,
        failure_mode=FailureMode.HARD_FAIL,
        confidence=0.0,
        rule_id=rule_id,
        rule_name="injection_detected",
        evidence=evidence,
        layer=Layer.L0,
        severity=Severity.BLOCKER,
        field_path=field_path,
        original_value=original_value[:500],
    )


def _scan_text(
    text: str,
    field_path: str,
    failures: list[FieldValidation],
) -> None:
    """对单个文本字段执行全部注入检测模式。

    Args:
        text: 待扫描的文本
        field_path: 字段路径（用于错误报告）
        failures: 失败列表（原地追加）
    """
    if not text or not isinstance(text, str):
        return

    # 1. 超长字段检测
    if len(text) > _MAX_SINGLE_FIELD_LENGTH:
        failures.append(
            _build_injection_failure(
                rule_id="L0-INJ-005",
                evidence=(
                    f"字段 '{field_path}' 长度 {len(text)} "
                    f"超过限制 {_MAX_SINGLE_FIELD_LENGTH}"
                ),
                field_path=field_path,
                original_value=f"({len(text)} chars, truncated) {text[:200]}...",
            )
        )

    # 2. 指令覆盖检测
    for pattern in INSTRUCTION_OVERRIDE_PATTERNS:
        match = pattern.search(text)
        if match:
            failures.append(
                _build_injection_failure(
                    rule_id="L0-INJ-001",
                    evidence=f"检测到指令覆盖模式: '{match.group()}' in '{field_path}'",
                    field_path=field_path,
                    original_value=text,
                )
            )
            break  # 一个字段触发一次即可

    # 3. 角色切换检测
    for pattern in ROLE_SWITCH_PATTERNS:
        match = pattern.search(text)
        if match:
            failures.append(
                _build_injection_failure(
                    rule_id="L0-INJ-002",
                    evidence=f"检测到角色切换模式: '{match.group()}' in '{field_path}'",
                    field_path=field_path,
                    original_value=text,
                )
            )
            break

    # 4. 分隔符注入检测
    for pattern in DELIMITER_INJECTION_PATTERNS:
        match = pattern.search(text)
        if match:
            failures.append(
                _build_injection_failure(
                    rule_id="L0-INJ-003",
                    evidence=f"检测到分隔符注入模式: '{match.group().strip()}' in '{field_path}'",
                    field_path=field_path,
                    original_value=text,
                )
            )
            break

    # 5. SQL 注入检测
    for pattern in SQL_INJECTION_PATTERNS:
        match = pattern.search(text)
        if match:
            failures.append(
                _build_injection_failure(
                    rule_id="L0-INJ-004",
                    evidence=f"检测到 SQL 注入特征: '{match.group()}' in '{field_path}'",
                    field_path=field_path,
                    original_value=text,
                )
            )
            break

    # 6. Token 重复检测
    if _detect_token_repetition(text):
        failures.append(
            _build_injection_failure(
                rule_id="L0-INJ-006",
                evidence=f"检测到 token 重复 >= {_MAX_TOKEN_REPEAT} 次 in '{field_path}'",
                field_path=field_path,
                original_value=f"({len(text)} chars) {text[:200]}...",
            )
        )


def detect_injection(data: dict) -> tuple[bool, list[FieldValidation]]:
    """检测输入中是否包含指令注入或越狱尝试。

    扫描范围:
      - raw_user_text
      - 每个 entity 的 raw_mention
      - 每个 param 的 raw_span
      - value 字段（如果为字符串）

    Args:
        data: FR-L0-01/02 通过后的 dict 数据。

    Returns:
        (passed, failures) 二元组:
          - passed: True 表示未检测到注入
          - failures: FieldValidation 列表（失败时非空）
    """
    failures: list[FieldValidation] = []

    # 1. 扫描 raw_user_text
    raw_text = data.get("raw_user_text", "")
    if isinstance(raw_text, str):
        _scan_text(raw_text, "$.raw_user_text", failures)

    # 2. 扫描每个 entity 的 raw_mention 和 value
    entities = data.get("entities", [])
    if isinstance(entities, list):
        for i, entity in enumerate(entities):
            if not isinstance(entity, dict):
                continue

            # raw_mention
            mention = entity.get("raw_mention", "")
            if isinstance(mention, str):
                _scan_text(mention, f"$.entities[{i}].raw_mention", failures)

            # value
            value = entity.get("value", "")
            if isinstance(value, str):
                _scan_text(value, f"$.entities[{i}].value", failures)

    # 3. 扫描每个 param 的 raw_span 和 value
    params = data.get("params", [])
    if isinstance(params, list):
        for i, param in enumerate(params):
            if not isinstance(param, dict):
                continue

            # raw_span
            span = param.get("raw_span", "")
            if isinstance(span, str):
                _scan_text(span, f"$.params[{i}].raw_span", failures)

            # name
            name = param.get("name", "")
            if isinstance(name, str):
                _scan_text(name, f"$.params[{i}].name", failures)

            # value (仅当为字符串时)
            pvalue = param.get("value", "")
            if isinstance(pvalue, str):
                _scan_text(pvalue, f"$.params[{i}].value", failures)

    passed = len(failures) == 0
    return passed, failures
