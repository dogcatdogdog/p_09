"""输入数据模型 — ValidationInput, EntityRef, ParamValue。

Phase 1 (T-1.0) 实现 Pydantic v2 模型定义。
参考: docs/需求文档-LLM输出校验中间件.md § 4.1

设计原则:
  - Pydantic v2 提供声明式校验，覆盖 FR-L0-02 的大部分检查
  - Validator 方法处理跨字段约束和自定义规则
  - 所有模型对额外字段宽容（不拒绝未知字段），校验由 L0 Schema Validator 显式执行
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from validation.models.output import EntityType

# ============================================================================
# 常量
# ============================================================================

# 规范 param_type（SRS § 4.1.1）
CANONICAL_PARAM_TYPES = frozenset({"numeric", "enum", "coordinate", "datetime", "string"})

# 上游常见别名 → 规范类型映射
PARAM_TYPE_ALIASES = {
    "float": "numeric",
    "int": "numeric",
    "integer": "numeric",
    "number": "numeric",
    "bool": "enum",
    "boolean": "enum",
    "str": "string",
    "text": "string",
    "time": "datetime",
    "date": "datetime",
    "geo": "coordinate",
    "coord": "coordinate",
    "latlon": "coordinate",
}

# L0 接受的 param_type 集合 = 规范类型 + 别名
VALID_PARAM_TYPES = CANONICAL_PARAM_TYPES | frozenset(PARAM_TYPE_ALIASES.keys())


def normalize_param_type(raw: str) -> str:
    """将上游 param_type 别名归一化为规范类型。

    >>> normalize_param_type("FLOAT")
    'numeric'
    >>> normalize_param_type("numeric")
    'numeric'
    """
    return PARAM_TYPE_ALIASES.get(raw.lower(), raw.lower())
MAX_RAW_USER_TEXT_LENGTH = 4096
MAX_ENTITIES = 20
MAX_PARAMS = 30
MAX_STRING_FIELD_LENGTH = 10_000


# ============================================================================
# EntityRef — 实体引用
# ============================================================================


class EntityRef(BaseModel):
    """NLP 输出的实体引用。

    对应 SRS § 4.1.1 EntityRef 结构。
    """

    type: EntityType
    """实体类型枚举 — 必须在 EntityType 中定义"""

    value: str = Field(min_length=1, max_length=MAX_STRING_FIELD_LENGTH)
    """实体标识值，如 "UAV-001", "ROUTE-R3" """

    confidence: float = Field(ge=0.0, le=1.0)
    """实体识别置信度 [0.0, 1.0]"""

    raw_mention: str = Field(min_length=1, max_length=MAX_STRING_FIELD_LENGTH)
    """用户原文中的实体片段，如 "M300一号机" """

    candidates: list[str] = Field(default_factory=list, max_length=20)
    """消歧候选列表（可选）"""

    @field_validator("confidence")
    @classmethod
    def _clamp_confidence(cls, v: float) -> float:
        """确保置信度在 [0, 1] 范围内。"""
        return max(0.0, min(1.0, v))


# ============================================================================
# ParamValue — 参数键值对
# ============================================================================


class ParamValue(BaseModel):
    """NLP 输出的参数键值对。

    对应 SRS § 4.1.1 ParamValue 结构。
    """

    name: str = Field(min_length=1, max_length=200)
    """参数名，如 "altitude_m", "speed_ms" """

    param_type: str
    """参数类型: numeric / enum / coordinate / datetime / string"""

    value: Any
    """参数值（类型取决于 param_type）"""

    confidence: float = Field(ge=0.0, le=1.0)
    """参数识别置信度 [0.0, 1.0]"""

    raw_span: str = Field(min_length=1, max_length=MAX_STRING_FIELD_LENGTH)
    """参数在原文中的文本片段"""

    unit: Optional[str] = Field(default=None, max_length=20)
    """单位: m, km, kg, s, min, h"""

    bounds: Optional[dict[str, Any]] = None
    """合法值域范围，如 {"min": 0, "max": 500}"""

    required: bool = False
    """是否必填参数"""

    default_value: Optional[Any] = None
    """缺失时的默认值"""

    @field_validator("param_type")
    @classmethod
    def _check_param_type(cls, v: str) -> str:
        """校验 param_type 是否为合法值（大小写不敏感），并归一化为规范类型。"""
        if v.lower() not in VALID_PARAM_TYPES:
            raise ValueError(f"非法参数类型 '{v}'，合法值: {sorted(VALID_PARAM_TYPES)}")
        return normalize_param_type(v)

    @field_validator("confidence")
    @classmethod
    def _clamp_confidence(cls, v: float) -> float:
        """确保置信度在 [0, 1] 范围内。"""
        return max(0.0, min(1.0, v))

    @field_validator("bounds")
    @classmethod
    def _check_bounds(cls, v: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
        """校验 bounds 结构（若提供）。"""
        if v is not None:
            if not isinstance(v, dict):
                raise ValueError("bounds 必须是 dict 类型")
            for key in v:
                if key not in ("min", "max"):
                    raise ValueError(f"bounds 不支持 '{key}' 键，仅支持 min/max")
        return v


# ============================================================================
# ValidationInput — 顶层输入结构
# ============================================================================


class ValidationInput(BaseModel):
    """校验中间件的标准输入结构。

    对应 SRS § 4.1.1 ValidationInput 结构。
    上游 Adapter 负责将各模块输出转换为此结构。

    Pydantic 会自动校验:
      - 必填字段存在性
      - 字段类型正确性
      - confidence ∈ [0, 1]
      - EntityType 枚举合法性
    """

    model_config = {"extra": "allow"}

    # -- 必须字段 ---------------------------------------------------------------

    raw_user_text: str = Field(min_length=0, max_length=MAX_RAW_USER_TEXT_LENGTH)
    """用户原始自然语言输入文本（可为空字符串但不可缺失）"""

    entities: list[EntityRef] = Field(min_length=1, max_length=MAX_ENTITIES)
    """NLP 输出的实体引用列表（至少 1 个实体）"""

    params: list[ParamValue] = Field(default_factory=list, max_length=MAX_PARAMS)
    """参数键值对列表"""

    session_id: str = Field(min_length=1, max_length=200)
    """会话标识，用于多轮交互和时空冲突检测"""

    timestamp: datetime
    """校验请求时间戳（ISO 8601）"""

    device_sn: str = Field(min_length=1, max_length=100)
    """发起请求的设备序列号"""

    # -- 可选字段 ---------------------------------------------------------------

    user_id: Optional[str] = Field(default=None, max_length=200)
    """用户标识"""

    user_role: Optional[str] = Field(default=None, max_length=100)
    """用户角色"""

    conversation_context: Optional[dict[str, Any]] = None
    """多轮对话上下文"""

    task_id: Optional[str] = Field(default=None, max_length=200)
    """关联任务 ID"""

    priority: Optional[str] = Field(default="normal", max_length=20)
    """任务优先级: low / normal / high / critical"""

    # -- 跨字段校验 -------------------------------------------------------------

    @model_validator(mode="after")
    def _check_entity_duplicates(self) -> "ValidationInput":
        """检查是否有重复的实体（同 type + value 组合）。"""
        seen: set[tuple[str, str]] = set()
        for i, entity in enumerate(self.entities):
            key = (entity.type.value, entity.value)
            if key in seen:
                raise ValueError(
                    f"entities[{i}] 重复: type={entity.type.value}, value={entity.value}"
                )
            seen.add(key)
        return self
