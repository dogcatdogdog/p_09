"""L0 编排器 — 串行执行三个校验器，短路退出。

执行顺序: JSON 合法性 → Schema 合规 → 注入检测

短路规则:
  - JSON 解析失败 → 立即 SHORT_CIRCUIT，后续步骤不执行
  - Schema 校验失败 → 立即 SHORT_CIRCUIT，后续步骤不执行
  - 注入检测失败 → 立即 SHORT_CIRCUIT

性能预算: < 5ms (总耗时)
"""

from __future__ import annotations

import time
from typing import Any, Union

from validation.l0.injection_detector import detect_injection
from validation.l0.json_validator import validate_json
from validation.l0.schema_validator import validate_schema
from validation.models.output import (
    FieldValidation,
    Layer,
    LayerResult,
)


class L0Orchestrator:
    """L0 层编排器 — 形态校验的总入口。

    串行执行三个校验器:
      1. JSON 合法性校验 (FR-L0-01)
      2. Schema 合规校验 (FR-L0-02)
      3. 注入检测 (FR-L0-03)

    任一步骤失败 → 短路退出，后续步骤不执行。
    """

    def __init__(self):
        self._field_validations: list[FieldValidation] = []

    # -- 公开 API ---------------------------------------------------------------

    def validate(
        self,
        raw_input: Union[str, dict, list],
    ) -> tuple[LayerResult, list[FieldValidation]]:
        """执行 L0 三层校验。

        Args:
            raw_input: 原始输入 — JSON 字符串或已解析的 dict。

        Returns:
            (layer_result, field_validations) 二元组:
              - layer_result: LayerResult 汇总
              - field_validations: 所有 FieldValidation 的完整列表
        """
        t_start = time.perf_counter()
        self._field_validations = []

        # Step 1: JSON 合法性校验 (FR-L0-01)
        json_passed, json_failures, parsed = validate_json(raw_input)
        self._field_validations.extend(json_failures)
        if not json_passed:
            return self._build_result(
                passed=False,
                early_exit=True,
                checks_executed=1,
                checks_passed=0,
                checks_failed=len(json_failures),
                duration_ms=self._elapsed_ms(t_start),
            )

        # Step 2: Schema 合规校验 (FR-L0-02)
        schema_passed, schema_failures, validated_input = validate_schema(parsed)
        self._field_validations.extend(schema_failures)
        if not schema_passed:
            return self._build_result(
                passed=False,
                early_exit=True,
                checks_executed=2,
                checks_passed=1,
                checks_failed=len(schema_failures),
                duration_ms=self._elapsed_ms(t_start),
            )

        # Step 3: 注入检测 (FR-L0-03)
        inj_passed, inj_failures = detect_injection(parsed)
        self._field_validations.extend(inj_failures)
        if not inj_passed:
            return self._build_result(
                passed=False,
                early_exit=True,
                checks_executed=3,
                checks_passed=2,
                checks_failed=len(inj_failures),
                duration_ms=self._elapsed_ms(t_start),
            )

        # All passed
        return self._build_result(
            passed=True,
            early_exit=False,
            checks_executed=3,
            checks_passed=3,
            checks_failed=0,
            duration_ms=self._elapsed_ms(t_start),
        )

    # -- 内部方法 ---------------------------------------------------------------

    def _build_result(
        self,
        *,
        passed: bool,
        early_exit: bool,
        checks_executed: int,
        checks_passed: int,
        checks_failed: int,
        duration_ms: float,
    ) -> tuple[LayerResult, list[FieldValidation]]:
        """构建 LayerResult 和字段验证列表。"""
        failure_summary = [
            fv.evidence[:200]
            for fv in self._field_validations
            if not fv.passed
        ]

        layer_result = LayerResult(
            layer=Layer.L0,
            passed=passed,
            checks_executed=checks_executed,
            checks_passed=checks_passed,
            checks_failed=checks_failed,
            checks_warning=0,
            early_exit=early_exit,
            failure_summary=failure_summary,
            layer_confidence=1.0 if passed else 0.0,
        )
        return layer_result, self._field_validations

    @staticmethod
    def _elapsed_ms(t_start: float) -> float:
        """计算从 t_start 到当前的耗时（毫秒）。"""
        return (time.perf_counter() - t_start) * 1000.0


# ============================================================================
# 便捷函数
# ============================================================================


def validate_l0(raw_input: Union[str, dict, list]) -> tuple[LayerResult, list[FieldValidation]]:
    """L0 校验便捷函数。

    >>> result, fields = validate_l0('{"raw_user_text": "hi", ...}')
    """
    orchestrator = L0Orchestrator()
    return orchestrator.validate(raw_input)
