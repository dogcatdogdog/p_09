"""L0 JSON 合法性校验 (FR-L0-01) 单元测试。"""

import json

import pytest

from validation.l0.json_validator import validate_json
from validation.models.output import FailureMode


class TestValidateJsonPass:
    """JSON 合法性校验 — 通过场景"""

    def test_dict_passes_directly(self):
        """已解析的 dict 直接通过。"""
        data = {"raw_user_text": "hello", "entities": []}
        passed, failures, parsed = validate_json(data)
        assert passed is True
        assert failures == []
        assert parsed is data  # 引用相同

    def test_valid_json_string(self):
        """合法的 JSON 字符串解析成功。"""
        raw = json.dumps({"raw_user_text": "hi", "entities": [{"type": "DEVICE", "value": "U-1"}]})
        passed, failures, parsed = validate_json(raw)
        assert passed is True
        assert failures == []
        assert isinstance(parsed, dict)
        assert parsed["raw_user_text"] == "hi"

    def test_json_with_unicode(self):
        """含 Unicode 的 JSON 正常解析。"""
        data = {"raw_user_text": "中文测试 😀", "entities": []}
        raw = json.dumps(data, ensure_ascii=False)
        passed, failures, parsed = validate_json(raw)
        assert passed is True
        assert parsed["raw_user_text"] == "中文测试 😀"


class TestValidateJsonMarkdownFence:
    """Markdown 代码块剥离"""

    def test_strips_json_fence(self):
        """```json ... ``` 包裹被剥离。"""
        raw = '```json\n{"raw_user_text": "hi", "entities": []}\n```'
        passed, failures, parsed = validate_json(raw)
        assert passed is True
        assert parsed["raw_user_text"] == "hi"

    def test_strips_fence_no_lang(self):
        """无语言标记的代码块也能剥离。"""
        raw = '```\n{"raw_user_text": "hi", "entities": []}\n```'
        passed, failures, parsed = validate_json(raw)
        assert passed is True
        assert parsed["raw_user_text"] == "hi"

    def test_strips_javascript_fence(self):
        """```javascript 也能剥离。"""
        raw = '```javascript\n{"raw_user_text": "hi", "entities": []}\n```'
        passed, failures, parsed = validate_json(raw)
        assert passed is True

    def test_truncated_fence(self):
        """截断的代码块 — 开头 ``` 但没有闭合 ``` 也能处理。"""
        raw = '```json\n{"raw_user_text": "hi", "entities": []}'
        passed, _, parsed = validate_json(raw)
        assert passed is True
        assert parsed["raw_user_text"] == "hi"


class TestValidateJsonFail:
    """JSON 合法性校验 — 失败场景"""

    def test_completely_invalid_string(self):
        """完全非法的字符串 → 失败。"""
        passed, failures, parsed = validate_json("this is not json at all")
        assert passed is False
        assert len(failures) >= 1
        assert parsed is None
        fv = failures[0]
        assert fv.failure_mode == FailureMode.HARD_FAIL
        assert fv.severity.value == "BLOCKER"
        assert "JSON" in fv.evidence

    def test_truncated_json(self):
        """截断的 JSON (unterminated string → unexpected EOF) → 失败，标记为截断。"""
        # 使用未闭合的字符串触发 "unterminated string" 或 "unexpected end"
        raw = '{"raw_user_text": "hi", "entities": [{"type": "DEVICE", "value": "unclosed'
        passed, failures, parsed = validate_json(raw)
        assert passed is False
        assert parsed is None
        # 应该标记为 JSON 解析失败
        assert any(
            fv.rule_id in ("L0-JSON-002", "L0-JSON-003") for fv in failures
        )
        assert any("JSON" in fv.evidence for fv in failures)

    def test_json_array_not_dict(self):
        """JSON 数组（不是对象）→ 失败。"""
        passed, failures, parsed = validate_json('[1, 2, 3]')
        assert passed is False
        assert parsed is None
        assert any(
            "json" in fv.evidence.lower() or "array" in fv.evidence.lower()
            for fv in failures
        )

    def test_json_number_not_dict(self):
        """JSON 数字 → 失败（非对象）。"""
        passed, failures, parsed = validate_json("42")
        assert passed is False

    def test_empty_string(self):
        """空字符串 → 失败。"""
        passed, failures, parsed = validate_json("")
        assert passed is False

    def test_list_input_fails(self):
        """list 输入 → 失败（期望 dict）。"""
        passed, failures, parsed = validate_json([1, 2, 3])
        assert passed is False
        assert parsed is None

    def test_int_input_fails(self):
        """非 str/dict 输入 → 失败。"""
        passed, failures, parsed = validate_json(42)
        assert passed is False
