"""L0 Schema 合规校验 (FR-L0-02)。

检测场景:
  - 必填字段缺失
  - 字段类型错误
  - 枚举值非法
  - 输入规模超限（raw_user_text > 4096, entities > 20, params > 30）
  - 重复实体检测
  - EntityRef/ParamValue 必填子字段校验

性能要求: < 2ms
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from validation.models.input import (
    MAX_ENTITIES,
    MAX_PARAMS,
    MAX_RAW_USER_TEXT_LENGTH,
    VALID_PARAM_TYPES,
    ValidationInput,
    normalize_param_type,
)
from validation.models.output import (
    EntityType,
    FailureMode,
    FieldValidation,
    Layer,
    Severity,
)

# ============================================================================
# 必填字段定义
# ============================================================================

REQUIRED_TOP_FIELDS = [
    "raw_user_text",
    "entities",
    "params",
    "session_id",
    "timestamp",
    "device_sn",
]

REQUIRED_ENTITY_FIELDS = ["type", "value", "confidence", "raw_mention"]
REQUIRED_PARAM_FIELDS = ["name", "param_type", "value", "confidence", "raw_span"]


def _is_valid_iso8601_datetime(value: Any) -> bool:
    """检查值是否为有效的 ISO 8601 datetime 字符串。"""
    if not isinstance(value, str):
        return False
    try:
        # Python 3.7+ fromisoformat 支持大多数 ISO 8601 格式
        # 但需要处理 'Z' 后缀
        normalized = value.replace("Z", "+00:00")
        datetime.fromisoformat(normalized)
        return True
    except (ValueError, TypeError):
        return False


def _validate_entity_type(type_value: Any) -> bool:
    """校验 entity type 是否为合法 EntityType 枚举值。"""
    if isinstance(type_value, EntityType):
        return True
    if isinstance(type_value, str):
        try:
            EntityType(type_value)
            return True
        except ValueError:
            return False
    return False


def _build_failure(
    rule_id: str,
    rule_name: str,
    evidence: str,
    field_path: str = "",
    original_value: Any = None,
) -> FieldValidation:
    """构建统一的 FieldValidation 失败记录。"""
    return FieldValidation(
        passed=False,
        failure_mode=FailureMode.HARD_FAIL,
        confidence=0.0,
        rule_id=rule_id,
        rule_name=rule_name,
        evidence=evidence,
        layer=Layer.L0,
        severity=Severity.BLOCKER,
        field_path=field_path,
        original_value=original_value,
    )


def validate_schema(data: dict) -> tuple[bool, list[FieldValidation], ValidationInput | None]:
    """校验 JSON 结构是否符合 ValidationInput 契约。

    Args:
        data: FR-L0-01 通过后的 dict 数据。

    Returns:
        (passed, failures, validated_input) 三元组:
          - passed: True 表示校验通过
          - failures: FieldValidation 列表（失败时非空）
          - validated_input: 解析后的 ValidationInput（成功时非 None）
    """
    failures: list[FieldValidation] = []

    # -- 1. 检查顶层必填字段存在性 ----------------------------------------------
    for field in REQUIRED_TOP_FIELDS:
        if field not in data:
            failures.append(
                _build_failure(
                    rule_id="L0-SCHEMA-001",
                    rule_name="missing_required_field",
                    evidence=f"缺失必填字段: '{field}'",
                    field_path=f"$.{field}",
                )
            )

    # 如果连 entities/params 都没有，提前退出（后续检查无意义）
    if "entities" not in data or "params" not in data:
        # 可能还有其他字段缺失，一并收集后返回
        if failures:
            return False, failures, None

    # -- 2. 检查 entities 是否为非空列表 ---------------------------------------
    entities = data.get("entities")
    if not isinstance(entities, list) or len(entities) == 0:
        failures.append(
            _build_failure(
                rule_id="L0-SCHEMA-002",
                rule_name="entities_empty_or_invalid",
                evidence="entities 必须是包含至少 1 个元素的列表",
                field_path="$.entities",
                original_value=str(entities)[:200],
            )
        )
        # entities 不可用，后续逐实体校验跳过
        if failures:
            return False, failures, None

    # -- 3. 检查 params 是否为列表 ---------------------------------------------
    params = data.get("params")
    if not isinstance(params, list):
        failures.append(
            _build_failure(
                rule_id="L0-SCHEMA-003",
                rule_name="params_invalid_type",
                evidence="params 必须是列表",
                field_path="$.params",
                original_value=str(params)[:200],
            )
        )

    # -- 4. 检查输入规模限制 (FR-L0-02 §8) -------------------------------------
    raw_text = data.get("raw_user_text", "")
    if isinstance(raw_text, str) and len(raw_text) > MAX_RAW_USER_TEXT_LENGTH:
        failures.append(
            _build_failure(
                rule_id="L0-SCHEMA-007",
                rule_name="raw_text_too_long",
                evidence=f"raw_user_text 长度 {len(raw_text)} 超过限制 {MAX_RAW_USER_TEXT_LENGTH}",
                field_path="$.raw_user_text",
                original_value=f"({len(raw_text)} chars)",
            )
        )

    if isinstance(entities, list) and len(entities) > MAX_ENTITIES:
        failures.append(
            _build_failure(
                rule_id="L0-SCHEMA-008",
                rule_name="too_many_entities",
                evidence=f"entities 数量 {len(entities)} 超过限制 {MAX_ENTITIES}",
                field_path="$.entities",
                original_value=f"{len(entities)} entities",
            )
        )

    if isinstance(params, list) and len(params) > MAX_PARAMS:
        failures.append(
            _build_failure(
                rule_id="L0-SCHEMA-009",
                rule_name="too_many_params",
                evidence=f"params 数量 {len(params)} 超过限制 {MAX_PARAMS}",
                field_path="$.params",
                original_value=f"{len(params)} params",
            )
        )

    # -- 5. 检查字段类型 -------------------------------------------------------
    # timestamp: 必须是有效 datetime
    ts = data.get("timestamp")
    if ts is not None:
        if isinstance(ts, str):
            if not _is_valid_iso8601_datetime(ts):
                failures.append(
                    _build_failure(
                        rule_id="L0-SCHEMA-005",
                        rule_name="invalid_timestamp",
                        evidence=f"timestamp '{ts}' 不是有效的 ISO 8601 datetime",
                        field_path="$.timestamp",
                        original_value=ts,
                    )
                )
        elif not isinstance(ts, datetime):
            # 可能是数字或其他格式
            failures.append(
                _build_failure(
                    rule_id="L0-SCHEMA-005",
                    rule_name="invalid_timestamp_type",
                    evidence=f"timestamp 类型错误: {type(ts).__name__}，期望 str (ISO 8601) 或 datetime",
                    field_path="$.timestamp",
                    original_value=str(ts)[:200],
                )
            )

    # 检查其他字符串字段类型
    for field in ["raw_user_text", "session_id", "device_sn"]:
        val = data.get(field)
        if val is not None and not isinstance(val, str):
            failures.append(
                _build_failure(
                    rule_id="L0-SCHEMA-004",
                    rule_name="field_type_mismatch",
                    evidence=f"'{field}' 类型错误: {type(val).__name__}，期望 str",
                    field_path=f"$.{field}",
                    original_value=str(val)[:200],
                )
            )

    # -- 6. 逐实体校验 ---------------------------------------------------------
    if isinstance(entities, list):
        seen_entities: set[tuple[str, str]] = set()
        for i, entity in enumerate(entities):
            if not isinstance(entity, dict):
                failures.append(
                    _build_failure(
                        rule_id="L0-SCHEMA-010",
                        rule_name="entity_not_dict",
                        evidence=f"entities[{i}] 不是 dict，类型: {type(entity).__name__}",
                        field_path=f"$.entities[{i}]",
                    )
                )
                continue

            # 6a. 检查 EntityRef 必填字段
            for efield in REQUIRED_ENTITY_FIELDS:
                if efield not in entity:
                    failures.append(
                        _build_failure(
                            rule_id="L0-SCHEMA-001",
                            rule_name="missing_entity_field",
                            evidence=f"entities[{i}] 缺失必填字段: '{efield}'",
                            field_path=f"$.entities[{i}].{efield}",
                        )
                    )

            # 6b. 检查 confidence 为 float 且在 [0, 1]
            conf = entity.get("confidence")
            if conf is not None and not isinstance(conf, (int, float)):
                failures.append(
                    _build_failure(
                        rule_id="L0-SCHEMA-004",
                        rule_name="field_type_mismatch",
                        evidence=f"entities[{i}].confidence 类型错误: {type(conf).__name__}",
                        field_path=f"$.entities[{i}].confidence",
                        original_value=str(conf)[:200],
                    )
                )
            elif isinstance(conf, (int, float)) and not (0.0 <= conf <= 1.0):
                failures.append(
                    _build_failure(
                        rule_id="L0-SCHEMA-006",
                        rule_name="confidence_out_of_range",
                        evidence=f"entities[{i}].confidence={conf} 超出 [0.0, 1.0] 范围",
                        field_path=f"$.entities[{i}].confidence",
                        original_value=conf,
                    )
                )

            # 6c. 检查 type 为合法 EntityType
            etype = entity.get("type")
            if etype is not None and not _validate_entity_type(etype):
                failures.append(
                    _build_failure(
                        rule_id="L0-SCHEMA-011",
                        rule_name="invalid_entity_type",
                        evidence=(
                            f"entities[{i}].type='{etype}' 不是合法 EntityType。"
                            f"合法值: {[e.value for e in EntityType]}"
                        ),
                        field_path=f"$.entities[{i}].type",
                        original_value=etype,
                    )
                )

            # 6d. 检查重复实体 (FR-L0-02 §7)
            if etype is not None and "value" in entity:
                ev = entity["value"]
                key = (str(etype) if isinstance(etype, str) else etype.value, str(ev))
                if key in seen_entities:
                    failures.append(
                        _build_failure(
                            rule_id="L0-SCHEMA-012",
                            rule_name="duplicate_entity",
                            evidence=(
                                f"entities[{i}] 重复: type={key[0]}, value={key[1]}"
                            ),
                            field_path=f"$.entities[{i}]",
                            original_value={"type": key[0], "value": key[1]},
                        )
                    )
                seen_entities.add(key)

    # -- 7. 逐参数校验 ---------------------------------------------------------
    if isinstance(params, list):
        for i, param in enumerate(params):
            if not isinstance(param, dict):
                failures.append(
                    _build_failure(
                        rule_id="L0-SCHEMA-010",
                        rule_name="param_not_dict",
                        evidence=f"params[{i}] 不是 dict，类型: {type(param).__name__}",
                        field_path=f"$.params[{i}]",
                    )
                )
                continue

            # 7a. 检查 ParamValue 必填字段
            for pfield in REQUIRED_PARAM_FIELDS:
                if pfield not in param:
                    failures.append(
                        _build_failure(
                            rule_id="L0-SCHEMA-001",
                            rule_name="missing_param_field",
                            evidence=f"params[{i}] 缺失必填字段: '{pfield}'",
                            field_path=f"$.params[{i}].{pfield}",
                        )
                    )

            # 7b. 检查 param_type 为合法值
            ptype = param.get("param_type")
            if ptype is not None and ptype.lower() not in VALID_PARAM_TYPES:
                failures.append(
                    _build_failure(
                        rule_id="L0-SCHEMA-013",
                        rule_name="invalid_param_type",
                        evidence=(
                            f"params[{i}].param_type='{ptype}' 非法。"
                            f"合法值: {sorted(VALID_PARAM_TYPES)}"
                        ),
                        field_path=f"$.params[{i}].param_type",
                        original_value=ptype,
                    )
                )

            # 7c. 检查 confidence 为 float 且在 [0, 1]
            pconf = param.get("confidence")
            if pconf is not None and not isinstance(pconf, (int, float)):
                failures.append(
                    _build_failure(
                        rule_id="L0-SCHEMA-004",
                        rule_name="field_type_mismatch",
                        evidence=f"params[{i}].confidence 类型错误: {type(pconf).__name__}",
                        field_path=f"$.params[{i}].confidence",
                        original_value=str(pconf)[:200],
                    )
                )
            elif isinstance(pconf, (int, float)) and not (0.0 <= pconf <= 1.0):
                failures.append(
                    _build_failure(
                        rule_id="L0-SCHEMA-006",
                        rule_name="confidence_out_of_range",
                        evidence=f"params[{i}].confidence={pconf} 超出 [0.0, 1.0] 范围",
                        field_path=f"$.params[{i}].confidence",
                        original_value=pconf,
                    )
                )

    # -- 8. 尝试 Pydantic 模型校验（兜底） ------------------------------------
    validated_input = None
    if not failures:
        try:
            validated_input = ValidationInput(**data)
        except PydanticValidationError as exc:
            for error in exc.errors():
                loc = " → ".join(str(p) for p in error["loc"])
                failures.append(
                    _build_failure(
                        rule_id="L0-SCHEMA-014",
                        rule_name="pydantic_validation_error",
                        evidence=f"{loc}: {error['msg']}",
                        field_path=f"$.{loc}",
                        original_value=error.get("input"),
                    )
                )

    passed = len(failures) == 0
    return passed, failures, validated_input
