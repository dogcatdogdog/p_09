"""
数据模型 — ValidationInput, EntityRef, ParamValue, 以及所有枚举和输出结构。

核心数据结构在 output.py 中（848 行，6 个 ADR 设计决策）。
"""

# 枚举当前定义在 output.py 中，T-0.2 将迁移到 enums.py
from validation.models.input import ValidationInput, EntityRef, ParamValue
from validation.models.output import (
    # Enums (T-0.2 迁移到 enums.py)
    Verdict,
    Layer,
    FailureMode,
    Severity,
    ValidationStatus,
    EntityType,
    MatchMethod,
    ClarificationType,
    # Output structures
    ValidationOutput,
    LayerResult,
    FieldValidation,
    EntityValidation,
    FuzzyMatchCandidate,
    StandardizedParams,
    CanonicalEntityRef,
    Waypoint,
    PayloadConfig,
    TimeWindow,
    DefaultFillRecord,
    ClarificationRequest,
    ClarificationOption,
    EscalationDetail,
    RejectionDetail,
    AuditTrail,
    RuleTrace,
    LayerTiming,
    VersionInfo,
)

__all__ = [
    # Enums
    "Verdict",
    "Layer",
    "FailureMode",
    "Severity",
    "ValidationStatus",
    "EntityType",
    "MatchMethod",
    "ClarificationType",
    # Input
    "ValidationInput",
    "EntityRef",
    "ParamValue",
    # Output
    "ValidationOutput",
    "LayerResult",
    "FieldValidation",
    "EntityValidation",
    "FuzzyMatchCandidate",
    "StandardizedParams",
    "CanonicalEntityRef",
    "Waypoint",
    "PayloadConfig",
    "TimeWindow",
    "DefaultFillRecord",
    "ClarificationRequest",
    "ClarificationOption",
    "EscalationDetail",
    "RejectionDetail",
    "AuditTrail",
    "RuleTrace",
    "LayerTiming",
    "VersionInfo",
]
