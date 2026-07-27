"""L0 Schema 合规校验 (FR-L0-02) 单元测试。"""

import pytest

from validation.l0.schema_validator import validate_schema
from validation.models.output import FailureMode


# ============================================================================
# 合法输入 fixture
# ============================================================================

def _valid_data(**overrides):
    """构建合法的输入数据，可通过 overrides 覆盖特定字段。"""
    data = {
        "raw_user_text": "使用M300一号机执行R-3航线巡检",
        "entities": [
            {
                "type": "DEVICE",
                "value": "UAV-001",
                "confidence": 0.95,
                "raw_mention": "M300一号机",
                "candidates": [],
            },
            {
                "type": "ROUTE",
                "value": "ROUTE-R3",
                "confidence": 0.92,
                "raw_mention": "R-3",
                "candidates": [],
            },
        ],
        "params": [
            {
                "name": "altitude_m",
                "param_type": "numeric",
                "value": 100.0,
                "confidence": 0.90,
                "raw_span": "高度100米",
                "unit": "m",
                "bounds": {"min": 0, "max": 500},
                "required": True,
                "default_value": None,
            }
        ],
        "session_id": "test-session-001",
        "timestamp": "2026-07-24T10:00:00Z",
        "device_sn": "1581F00000000001",
    }
    data.update(overrides)
    return data


class TestValidateSchemaPass:
    """Schema 校验 — 通过场景"""

    def test_valid_input_passes(self):
        """合法输入应完全通过。"""
        data = _valid_data()
        passed, failures, model = validate_schema(data)
        assert passed is True
        assert failures == []
        assert model is not None
        assert model.raw_user_text == data["raw_user_text"]

    def test_minimal_valid_input(self):
        """最简合法输入（只有 1 个实体，0 个参数）。"""
        data = _valid_data(
            entities=[
                {
                    "type": "DEVICE",
                    "value": "UAV-001",
                    "confidence": 0.95,
                    "raw_mention": "一号机",
                    "candidates": [],
                }
            ],
            params=[],
        )
        passed, failures, model = validate_schema(data)
        assert passed is True
        assert len(model.entities) == 1
        assert len(model.params) == 0

    def test_all_entity_types_accepted(self):
        """所有 9 种 EntityType 都应被接受。"""
        from validation.models.output import EntityType
        all_types = [e.value for e in EntityType]
        entities = []
        for t in all_types:
            entities.append({
                "type": t,
                "value": f"TEST-{t}",
                "confidence": 0.9,
                "raw_mention": f"test_{t}",
                "candidates": [],
            })
        data = _valid_data(entities=entities, params=[])
        passed, failures, _ = validate_schema(data)
        assert passed is True, f"Failed with: {[(f.rule_name, f.evidence) for f in failures]}"

    def test_params_empty_list_accepted(self):
        """params 为空列表时通过。"""
        data = _valid_data(params=[])
        passed, _, _ = validate_schema(data)
        assert passed is True

    def test_optional_fields_accepted(self):
        """可选字段存在时应被接受。"""
        data = _valid_data()
        data["user_id"] = "user-123"
        data["user_role"] = "pilot"
        data["task_id"] = "task-456"
        data["priority"] = "high"
        passed, _, model = validate_schema(data)
        assert passed is True
        assert model.user_id == "user-123"


class TestValidateSchemaMissingFields:
    """Schema 校验 — 必填字段缺失"""

    def test_missing_raw_user_text(self):
        """缺失 raw_user_text → 失败。"""
        data = _valid_data()
        del data["raw_user_text"]
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("raw_user_text" in fv.field_path for fv in failures)

    def test_missing_entities(self):
        """缺失 entities → 失败。"""
        data = _valid_data()
        del data["entities"]
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("entities" in fv.field_path for fv in failures)

    def test_missing_params(self):
        """缺失 params → 失败。"""
        data = _valid_data()
        del data["params"]
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("params" in fv.field_path for fv in failures)

    def test_missing_session_id(self):
        """缺失 session_id → 失败。"""
        data = _valid_data()
        del data["session_id"]
        passed, failures, _ = validate_schema(data)
        assert passed is False

    def test_missing_timestamp(self):
        """缺失 timestamp → 失败。"""
        data = _valid_data()
        del data["timestamp"]
        passed, failures, _ = validate_schema(data)
        assert passed is False

    def test_missing_device_sn(self):
        """缺失 device_sn → 失败。"""
        data = _valid_data()
        del data["device_sn"]
        passed, failures, _ = validate_schema(data)
        assert passed is False


class TestValidateSchemaEntities:
    """Schema 校验 — 实体字段校验"""

    def test_entities_empty_list(self):
        """entities 为空列表 → 失败。"""
        data = _valid_data(entities=[])
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("entities" in fv.field_path for fv in failures)

    def test_entity_missing_type(self):
        """EntityRef 缺失 type → 失败。"""
        data = _valid_data()
        del data["entities"][0]["type"]
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("type" in fv.field_path for fv in failures)

    def test_entity_missing_value(self):
        """EntityRef 缺失 value → 失败。"""
        data = _valid_data()
        del data["entities"][0]["value"]
        passed, failures, _ = validate_schema(data)
        assert passed is False

    def test_entity_missing_confidence(self):
        """EntityRef 缺失 confidence → 失败。"""
        data = _valid_data()
        del data["entities"][0]["confidence"]
        passed, failures, _ = validate_schema(data)
        assert passed is False

    def test_entity_invalid_type(self):
        """EntityRef.type 非合法枚举值 → 失败。"""
        data = _valid_data()
        data["entities"][0]["type"] = "SPACESHIP"
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("type" in fv.field_path for fv in failures)

    def test_entity_confidence_out_of_range(self):
        """EntityRef.confidence 超出 [0, 1] → 失败。"""
        data = _valid_data()
        data["entities"][0]["confidence"] = 1.5
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("confidence" in fv.field_path for fv in failures)

    def test_entity_negative_confidence(self):
        """EntityRef.confidence 为负 → 失败。"""
        data = _valid_data()
        data["entities"][0]["confidence"] = -0.1
        passed, failures, _ = validate_schema(data)
        assert passed is False

    def test_duplicate_entities(self):
        """重复实体 (同 type+value) → 失败。"""
        data = _valid_data()
        # 将第二个实体改为与第一个相同的 type+value
        data["entities"][1] = {
            "type": "DEVICE",
            "value": "UAV-001",
            "confidence": 0.88,
            "raw_mention": "M300",
            "candidates": [],
        }
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("duplicate" in fv.rule_name.lower() or "重复" in fv.evidence
                   for fv in failures)


class TestValidateSchemaParams:
    """Schema 校验 — 参数字段校验"""

    def test_param_missing_name(self):
        """ParamValue 缺失 name → 失败。"""
        data = _valid_data()
        del data["params"][0]["name"]
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("name" in fv.field_path for fv in failures)

    def test_param_invalid_type(self):
        """ParamValue.param_type 非法 → 失败。"""
        data = _valid_data()
        data["params"][0]["param_type"] = "unknown_type_xyz"
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("param_type" in fv.field_path for fv in failures)

    def test_param_confidence_out_of_range(self):
        """ParamValue.confidence 超出 [0, 1] → 失败。"""
        data = _valid_data()
        data["params"][0]["confidence"] = 2.0
        passed, failures, _ = validate_schema(data)
        assert passed is False

    def test_param_not_dict(self):
        """params 中的元素不是 dict → 失败。"""
        data = _valid_data(params=["not a dict"])
        passed, failures, _ = validate_schema(data)
        assert passed is False


class TestValidateSchemaSizeLimits:
    """Schema 校验 — 输入规模限制"""

    def test_raw_user_text_too_long(self):
        """raw_user_text 超过 4096 字符 → 失败。"""
        data = _valid_data(raw_user_text="x" * 5000)
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("raw_user_text" in fv.field_path for fv in failures)

    def test_too_many_entities(self):
        """entities 超过 20 个 → 失败。"""
        entities = [
            {"type": "DEVICE", "value": f"DEV-{i}", "confidence": 0.9, "raw_mention": f"d{i}"}
            for i in range(25)
        ]
        data = _valid_data(entities=entities, params=[])
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("entities" in fv.field_path for fv in failures)

    def test_too_many_params(self):
        """params 超过 30 个 → 失败。"""
        params = [
            {"name": f"p{i}", "param_type": "numeric", "value": i, "confidence": 0.9, "raw_span": f"s{i}"}
            for i in range(35)
        ]
        data = _valid_data(params=params)
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("params" in fv.field_path for fv in failures)

    def test_boundary_20_entities(self):
        """恰好 20 个 entities → 通过。"""
        entities = [
            {"type": "DEVICE", "value": f"DEV-{i}", "confidence": 0.9, "raw_mention": f"d{i}"}
            for i in range(20)
        ]
        data = _valid_data(entities=entities, params=[])
        passed, _, _ = validate_schema(data)
        assert passed is True

    def test_boundary_30_params(self):
        """恰好 30 个 params → 通过。"""
        params = [
            {"name": f"p{i}", "param_type": "numeric", "value": i, "confidence": 0.9, "raw_span": f"s{i}"}
            for i in range(30)
        ]
        data = _valid_data(params=params)
        passed, _, _ = validate_schema(data)
        assert passed is True


class TestValidateSchemaTimestamp:
    """Schema 校验 — timestamp 字段"""

    def test_invalid_timestamp_string(self):
        """非 ISO 8601 格式的 timestamp → 失败。"""
        data = _valid_data(timestamp="yesterday morning")
        passed, failures, _ = validate_schema(data)
        assert passed is False
        assert any("timestamp" in fv.field_path for fv in failures)

    def test_timestamp_wrong_type(self):
        """timestamp 不是 str 或 datetime → 失败。"""
        data = _valid_data(timestamp=1234567890)
        passed, failures, _ = validate_schema(data)
        assert passed is False
