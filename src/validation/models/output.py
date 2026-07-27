"""
LLM 输出校验中间件 — 输出数据结构定义
==========================================

校验流水线: 输入 → L0(形态) → L1(事实) → L2(约束) → 路由决策 → 输出
每一层均可提前 REJECT。

路由决策五级分类:
  PASS                — 置信度 >= 0.85，自动下发
  PASSED_WITH_WARNING — 置信度 0.70-0.85 或软约束触发，下发但带警告
  CLARIFY             — 置信度 0.50-0.69 或语义模糊，反问用户
  ESCALATED           — 置信度 0.30-0.49 或安全关键模糊，转人工
  REJECTED            — 置信度 < 0.30 或违反硬约束，阻断

对齐的开源模式:
  gateframe  → ValidationResult { passed, failure_mode, confidence, rule_name, evidence, layer }
  groundlens → Audit Packet { geometric_scores, rule_violations, hallucination_flags }
  EGA        → { accepted_claims, rejected_claims, per_claim_verdicts }

设计原则:
  1. 每个被校验的实体/参数 = EGA 的一个 claim（逐字段 verdict）
  2. 每个字段的校验结果 = gateframe ValidationResult
  3. 几何/空间校验 = groundlens Audit Packet（归入 L2）
  4. 输出本身是 canonical form，下游按 verdict 做 adapter 映射
  5. 同一输入 + 同一 KB 状态 → 输出完全一致（version_info 确保可复现）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from typing import Any, Optional

# ============================================================================
# 枚举定义
# ============================================================================


class Verdict(Enum):
    """路由决策五级分类"""

    PASS = "PASS"
    PASSED_WITH_WARNING = "PASSED_WITH_WARNING"
    CLARIFY = "CLARIFY"
    ESCALATED = "ESCALATED"
    REJECTED = "REJECTED"


class Layer(Enum):
    """校验层"""

    L0 = "L0"  # 形态层: JSON 合法性、Schema 合规、注入检测
    L1 = "L1"  # 事实层: 实体存在性、值域越界、模糊匹配
    L2 = "L2"  # 约束层: 跨参数组合约束（能力匹配、时空冲突、法规）


class FailureMode(Enum):
    """失败模式 — gateframe 四模式"""

    HARD_FAIL = "HARD_FAIL"  # 不可恢复 → REJECT
    SOFT_FAIL = "SOFT_FAIL"  # 可降级 → WARNING
    RETRY = "RETRY"  # 可重试 → 反馈 LLM 重生成
    SILENT_FAIL = "SILENT_FAIL"  # 静默失败 → 仅告警+审计


class Severity(Enum):
    """严重程度"""

    BLOCKER = "BLOCKER"  # 阻断性
    WARNING = "WARNING"  # 警告性
    INFO = "INFO"  # 信息性


class ValidationStatus(Enum):
    """单条规则的校验结果"""

    PASS = "PASS"
    FAIL = "FAIL"
    WARNING = "WARNING"
    SKIPPED = "SKIPPED"  # 规则因前置条件不满足而跳过


class EntityType(Enum):
    """无人机巡检领域实体类型"""

    DEVICE = "DEVICE"  # 无人机设备
    ROUTE = "ROUTE"  # 航线
    AIRPORT = "AIRPORT"  # 机场/起降点
    MISSION_ZONE = "MISSION_ZONE"  # 任务区域
    PERSONNEL = "PERSONNEL"  # 人员（飞手、观察员）
    SENSOR = "SENSOR"  # 传感器
    PAYLOAD = "PAYLOAD"  # 载荷
    ALGORITHM = "ALGORITHM"  # 算法/检测模型
    TASK = "TASK"  # 任务


class MatchMethod(Enum):
    """实体匹配方式"""

    EXACT = "EXACT"  # 精确匹配
    FUZZY = "FUZZY"  # 模糊匹配（pg_trgm / Levenshtein）
    EMBEDDING = "EMBEDDING"  # 语义向量匹配
    DEFAULT = "DEFAULT"  # 使用默认值填充
    NOT_FOUND = "NOT_FOUND"  # 未找到任何匹配


class ClarificationType(Enum):
    """反问类型"""

    AMBIGUOUS_ENTITY = "AMBIGUOUS_ENTITY"  # 实体消歧: "R-3 还是 R-7?"
    MISSING_CRITICAL = "MISSING_CRITICAL"  # 缺失关键参数: "请提供飞行高度"
    CONFLICTING_CONSTRAINT = "CONFLICTING_CONSTRAINT"  # 约束冲突: "A 和 B 互斥，请选择"
    VALUE_RANGE_AMBIGUOUS = "VALUE_RANGE_AMBIGUOUS"  # 值域模糊: "高度 100-120，请确认具体值"


# ============================================================================
# 版本信息 — always 字段
# ============================================================================


@dataclass(frozen=True)
class VersionInfo:
    """校验配置版本快照，确保输出可复现。

    同一 (输入, KB 状态, VersionInfo) → 同一输出。
    """

    schema_version: str
    """本输出 schema 的语义版本号，如 "2.1.0" """

    rule_set_version: str
    """校验规则集版本，如 "r20260714.1" """

    kb_version: str
    """知识库版本，如 "kb20260721.3" """

    kb_snapshot_id: Optional[str] = None
    """KB 快照 ID（如 DB transaction ID / git commit SHA）。
    为 None 表示使用实时 KB（不保证可复现）。"""

    pipeline_config_hash: Optional[str] = None
    """校验管道配置的 SHA256 哈希（规则权重、阈值等超参数）。
    为 None 表示使用当前配置。"""


# ============================================================================
# L0 / L1 / L2 层汇总 — always 字段
# ============================================================================


@dataclass
class LayerResult:
    """单层校验结果汇总。"""

    layer: Layer
    passed: bool
    """该层是否全部通过（passed=True 时 failures 为空列表）"""

    checks_executed: int = 0
    checks_passed: int = 0
    checks_failed: int = 0
    checks_warning: int = 0

    early_exit: bool = False
    """该层是否因阻断性失败而提前终止整个流水线"""

    failure_summary: list[str] = field(default_factory=list)
    """失败项简要描述列表，如 ["H-003 battery_insufficient", "S-012 no_fly_zone"]"""

    layer_confidence: float = 1.0
    """该层产出的置信度修正因子 [0, 1]。最终 overall_confidence = ∏ layer_confidence"""


# ============================================================================
# 逐字段校验结果 — gateframe ValidationResult + EGA claim 模式
# ============================================================================


@dataclass
class FieldValidation:
    """单个字段的校验结果 — 对齐 gateframe ValidationResult。

    每个被校验的实体字段/参数槽位 都是 EGA 的一个 "claim"，此结构表达
    该 claim 是被接受(accepted)还是被拒绝(rejected)。
    """

    # -- gateframe 核心字段 --------------------------------------------------
    passed: bool
    """该字段是否通过校验"""

    failure_mode: Optional[FailureMode] = None
    """失败模式。passed=True 时为 None"""

    confidence: float = 1.0
    """该字段的独立置信度 [0, 1]。passed=False 时通常 < 阈值"""

    rule_id: Optional[str] = None
    """触发的校验规则 ID，如 "H-003", "S-012", "C-007"。
    前缀: H=Hard(硬约束), S=Soft(软约束), C=Cross(跨参数), G=Geo(地理)"""

    rule_name: Optional[str] = None
    """规则名称，如 "battery_insufficient", "no_fly_zone_violation" """

    evidence: str = ""
    """人类可读的证据/原因，如 "电池剩余容量 23% < 安全阈值 30%（含 RTH 裕度）" """

    layer: Layer = Layer.L0
    """校验规则所属层级"""

    severity: Severity = Severity.INFO

    # -- 扩展字段 ------------------------------------------------------------
    field_path: str = ""
    """字段路径，如 "task.altitude", "entities[0].route_id" """

    original_value: Optional[Any] = None
    """LLM 输出的原始值"""

    resolved_value: Optional[Any] = None
    """校验后解析/修正的值（模糊匹配→规范 ID，坐标→WGS84，时间→ISO 8601）"""

    suggestions: list[str] = field(default_factory=list)
    """修复建议列表，如 ["建议使用 R-3 航线（距离最近）"] """

    sub_checks: list[FieldValidation] = field(default_factory=list)
    """子校验项（用于复杂字段的嵌套校验，如载荷配置包含多个子字段）"""


@dataclass
class FuzzyMatchCandidate:
    """模糊匹配候选项 — 当 MatchMethod 为 FUZZY 或 EMBEDDING 时产出"""

    canonical_id: str
    """规范实体 ID，如 "ROUTE-R3" """

    canonical_label: str
    """规范实体名称，如 "R-3 东部海岸航线" """

    score: float
    """匹配置信度 [0, 1]。精确匹配为 1.0"""

    match_method: MatchMethod = MatchMethod.FUZZY
    """匹配算法"""

    match_detail: str = ""
    """匹配细节，如 "Levenshtein 距离=2, trigram 相似度=0.87" """


# ============================================================================
# 实体级校验 — EGA claim 模式 + groundlens 幻觉标志
# ============================================================================


@dataclass
class EntityValidation:
    """单个实体的校验结果 — 对应 EGA 的一个 claim 的完整 verdict。

    汇总该实体下所有字段的 FieldValidation，产出实体级的 accepted/rejected 判决。
    """

    entity_type: EntityType
    """实体类型"""

    original_value: str
    """LLM 输出的原始实体文本，如 "R-3航线" """

    resolved_canonical_id: Optional[str] = None
    """解析后的规范 ID。未找到时为 None"""

    resolved_canonical_label: Optional[str] = None
    """解析后的规范名称，如 "R-3 东部海岸巡检航线" """

    match_method: MatchMethod = MatchMethod.NOT_FOUND
    """匹配方式"""

    entity_confidence: float = 0.0
    """该实体的综合置信度（该实体下所有字段置信度的加权平均）"""

    accepted: bool = False
    """EGA 模式: 该实体是否被接受（可下发执行）"""

    # -- 逐字段 verdict（gateframe ValidationResult 列表）--------------------
    field_verdicts: list[FieldValidation] = field(default_factory=list)
    """该实体下每个字段的校验结果。空列表 = 未做逐字段校验"""

    # -- 模糊匹配候选 --------------------------------------------------------
    fuzzy_candidates: list[FuzzyMatchCandidate] = field(default_factory=list)
    """模糊匹配时的候选列表，按 score 降序排列"""

    # -- groundlens 幻觉标志 ------------------------------------------------
    hallucination_flags: list[str] = field(default_factory=list)
    """幻觉标志列表。对齐 groundlens hallucination_flags。
    可能值:
      "ENTITY_NOT_IN_KB"          — 实体在 KB 中不存在
      "CHIMERA_ENTITY"            — 两个真实实体拼接成的幻觉实体
      "CONTEXT_POLLUTION"         — 上轮对话实体错误延续
      "UNGROUNDED_ENTITY"         — LLM 输出无原文支撑的实体
      "ATTRIBUTE_CONFLICT"        — 属性冲突（如名称指 A 但 code 指 B）
    """

    # -- 审计/调试 -----------------------------------------------------------
    kb_lookup_time_ms: Optional[float] = None
    """KB 查询耗时（毫秒）"""

    kb_source: Optional[str] = None
    """KB 数据来源，如 "postgres::entities_v2", "redis::device_status" """


# ============================================================================
# 标准化参数 — conditional: PASS / PASSED_WITH_WARNING
# ============================================================================


@dataclass
class CanonicalEntityRef:
    """标准化实体引用 — 下游可直接使用。"""

    entity_type: EntityType
    canonical_id: str
    canonical_label: str
    metadata: dict[str, Any] = field(default_factory=dict)
    """领域元数据，如 {"imo": "1234567", "lo_code": "CNSHA"} 等"""


@dataclass
class Waypoint:
    """航点"""

    latitude: float  # WGS84
    longitude: float  # WGS84
    altitude_m: float  # 相对起飞点高度（米）
    order: int  # 航点序号 (1-based)
    action: Optional[str] = None  # 航点动作: "hover", "photo", "video", "land"


@dataclass
class PayloadConfig:
    """载荷配置"""

    payload_id: str
    payload_type: str
    sensor_id: Optional[str] = None
    algorithm_id: Optional[str] = None
    settings: dict[str, Any] = field(default_factory=dict)
    """载荷参数，如 {"resolution": "4K", "fps": 30} """


@dataclass
class TimeWindow:
    """时间窗口（ISO 8601 标准化）"""

    start_iso8601: str  # "2026-07-24T08:00:00+08:00"
    end_iso8601: str  # "2026-07-24T10:00:00+08:00"
    timezone: str = "Asia/Shanghai"


@dataclass
class DefaultFillRecord:
    """可选参数默认值填充记录 — 全透明，下游可知哪些参数非用户指定"""

    field_path: str
    """被填充的字段路径"""

    default_value: Any
    """填充的默认值"""

    default_source: str
    """默认值来源，如 "system_default", "device_profile:DJI-M300", "mission_template:weekly_patrol" """

    reason: str = ""
    """填充原因，如 "可选参数未指定，使用设备预设值" """


@dataclass
class StandardizedParams:
    """标准化参数 — 下游（MCP 控制服务）可直接执行的指令。

    仅在 verdict 为 PASS 或 PASSED_WITH_WARNING 时产出。
    所有值已完成: 实体 ID 规范化、坐标 WGS84、时间 ISO 8601、默认值填充。
    """

    entities: dict[str, CanonicalEntityRef] = field(default_factory=dict)
    """已解析的实体映射。key: 实体角色名, value: 规范引用。
    例: {"device": CanonicalEntityRef(DEVICE, "DJI-M300-01", ...),
          "route": CanonicalEntityRef(ROUTE, "ROUTE-R3", ...)}"""

    task_params: dict[str, Any] = field(default_factory=dict)
    """标准化任务参数字典。具体字段由下游 schema 定义，校验中间件不强制结构。
    典型字段: device_id, route_id, mission_type, waypoints, altitude_m,
             speed_ms, payload_config, schedule, safety_margin_m 等"""

    waypoints: list[Waypoint] = field(default_factory=list)
    """标准化航点列表 — 如果任务包含航点"""

    payload_config: Optional[PayloadConfig] = None
    """标准化载荷配置 — 如果任务指定载荷"""

    schedule: Optional[TimeWindow] = None
    """标准化时间窗口 — 如果任务指定时间"""

    coordinate_system: str = "WGS84"
    """坐标系统: 始终为 "WGS84"。如原始输入为 GCJ-02 或 BD-09，已完成转换"""

    filled_defaults: list[DefaultFillRecord] = field(default_factory=list)
    """默认值填充记录。下游可据此判断哪些参数是推断的而非用户指定的"""

    warnings: list[str] = field(default_factory=list)
    """非阻断性警告文本列表（仅 PASSED_WITH_WARNING 时非空）"""


# ============================================================================
# CLARIFY 反问 — conditional: verdict == CLARIFY
# ============================================================================


@dataclass
class ClarificationOption:
    """反问候选项 — 供 UI 渲染按钮或语音播报选项"""

    option_id: str
    """选项唯一标识，如 "opt_R-3" """

    label: str
    """按钮/播报文本，如 "R-3 东部海岸航线" """

    description: str = ""
    """补充说明，如 "距离当前起飞点 2.3km，上次巡检 7月20日" """

    confidence: float = 0.0
    """如果用户选择此项，对应的置信度 [0, 1]"""

    rank: int = 1
    """排名 (1-based)，1 为推荐选项"""

    payload: dict[str, Any] = field(default_factory=dict)
    """结构化 payload。用户选择后，下游可直接用此 payload 填充参数。
    例: {"route_id": "ROUTE-R3", "route_label": "R-3 东部海岸航线"}"""


@dataclass
class ClarificationRequest:
    """反问请求 — 当 LLM 输出存在歧义需要用户确认时产出。

    设计为语音和 UI 双模友好: natural_language 供 TTS 播报,
    options 供界面渲染按钮/卡片。
    """

    natural_language: str
    """自然语言反问文本，可直接送入 TTS。
    例: "您说的是航线 R-3（东部海岸，置信度 72%）还是 R-7（南部山区，置信度 68%）？" """

    clarification_type: ClarificationType = ClarificationType.AMBIGUOUS_ENTITY

    ambiguous_slot: str = ""
    """歧义所在的参数槽位，如 "route_id", "device_id" """

    options: list[ClarificationOption] = field(default_factory=list)
    """候选选项列表，按 rank 升序排列。UI 应据此渲染选择按钮"""

    context_hint: str = ""
    """上下文提示，帮助用户决策。如 "R-3 距离最近但上次巡检仅 4 天前，R-7 已 14 天未检" """

    allow_multi_select: bool = False
    """是否允许多选"""

    allow_custom_input: bool = False
    """是否允许用户自行输入（而非仅从候选中选择）"""

    timeout_seconds: int = 300
    """反问超时时间（秒），超时后自动升级为 ESCALATED"""


# ============================================================================
# ESCALATED 转人工 — conditional: verdict == ESCALATED
# ============================================================================


@dataclass
class EscalationDetail:
    """转人工详情 — 当系统无法自动决策、需要人工介入时产出。"""

    reason: str
    """转人工原因，如 "置信度 0.37 低于 CLARIFY 下限，且涉及安全关键参数（飞行高度越界）" """

    failed_rules: list[str] = field(default_factory=list)
    """导致升级的规则 ID 列表，如 ["H-001", "C-007"] """

    suggested_action: str = ""
    """建议人工采取的行动，如 "请确认 R-3 航线是否已移除临时禁飞区限制" """

    operator_role: str = ""
    """推荐的处理角色，如 "flight_dispatcher", "safety_officer" """

    priority: str = "NORMAL"
    """优先级: "LOW", "NORMAL", "HIGH", "CRITICAL" """

    partial_params: Optional[StandardizedParams] = None
    """可部分放行的参数 — EGA adapter 模式: 可信字段已就绪，
    仅隔离不可信字段，人工只需补全缺失部分"""

    ttl_seconds: int = 3600
    """转人工工单的有效期（秒），超时需重新校验"""


# ============================================================================
# REJECTED 阻断 — conditional: verdict == REJECTED
# ============================================================================


@dataclass
class RejectionDetail:
    """阻断详情 — 当校验结果不可接受、请求被完全拒绝时产出。"""

    reason: str
    """阻断原因，如 "违反硬约束 H-003: 电池剩余容量不足（18% < 30%）" """

    failed_rules: list[str] = field(default_factory=list)
    """导致阻断的规则 ID 列表（硬约束）"""

    blocked_entities: list[EntityValidation] = field(default_factory=list)
    """被阻断的实体/参数详情"""

    retry_allowed: bool = False
    """是否允许用户修改参数后重试"""

    retry_suggestions: list[str] = field(default_factory=list)
    """重试建议，如 ["请更换为电量 > 50% 的设备", "请等待设备维修完成后重试"] """

    llm_regeneration_hint: Optional[str] = None
    """Instructor retry-with-feedback 模式的反馈文本。
    非 None 时，上游可据此要求 LLM 重新生成，而非直接拒绝用户请求。
    例: "航线 R-3 的指定设备 DJI-M300-02 当前电量为 18%，请重新选择可用设备。" """


# ============================================================================
# 审计追踪 — debug_only
# ============================================================================


@dataclass
class LayerTiming:
    """单层校验耗时 — 性能监控用"""

    layer: Layer
    start_iso8601: str
    end_iso8601: str
    duration_ms: float
    checks_executed: int
    checks_passed: int
    checks_failed: int
    early_exit: bool = False
    """是否在该层提前退出流水线"""


@dataclass
class RuleTrace:
    """单条规则的完整执行轨迹 — 可追溯到具体规则 ID 和输入值。"""

    rule_id: str
    """规则 ID，如 "H-003", "C-007" """

    rule_name: str
    """规则名称，如 "battery_insufficient" """

    layer: Layer

    entity_ref: Optional[str] = None
    """关联实体引用，如 "entities[0]" """

    field_ref: Optional[str] = None
    """关联字段引用，如 "battery_soc" """

    status: ValidationStatus = ValidationStatus.SKIPPED
    """该规则的执行结果"""

    input_values: dict[str, Any] = field(default_factory=dict)
    """规则评估时的输入值快照，如 {"battery_soc": 0.18, "rth_margin": 0.12} """

    evidence: str = ""
    """证据/原因说明"""

    duration_us: int = 0
    """该规则评估耗时（微秒）"""

    timestamp_iso8601: str = ""
    """规则评估时间戳"""


@dataclass
class AuditTrail:
    """完整审计追踪 — 逐层、逐规则的校验记录。

    仅在 debug_only 模式下产出（或通过配置开关控制）。
    """

    layer_timings: list[LayerTiming] = field(default_factory=list)
    total_duration_ms: float = 0.0
    rule_traces: list[RuleTrace] = field(default_factory=list)
    version_info: Optional[VersionInfo] = None

    # -- 横切审计 -----------------------------------------------------------
    toctou_guard_passed: bool = True
    """TOCTOU 保护: 校验通过到输出生成期间，KB 状态是否未发生变更。
    False 表示存在竞态窗口，下游需重新校验。"""

    toctou_guard_detail: str = ""
    """TOCTOU 保护详情，如 "KB snapshot seq=1042 → 1045 changed during validation" """


# ============================================================================
# 核心输出结构 — ValidationOutput
# ============================================================================


@dataclass
class ValidationOutput:
    """LLM 输出校验中间件的顶层输出结构。

    字段按可见性分为三个层级:
      [always]       — 所有 verdict 都有的字段
      [conditional]  — 特定 verdict 才有的字段（为 None 表示不适用）
      [debug/audit]  — 仅在调试/审计模式下产出

    下游 Adapter 映射:
      MCP 控制服务 → 读取 verdict + standardized_params (if PASS/WARNING)
      语音助手     → 读取 verdict + clarification (if CLARIFY)
      调度系统     → 读取 verdict + standardized_params + partial_params (if ESCALATED)
      审计系统     → 读取全部（含 audit_trail, entity_validations）
    """

    # ========================================================================
    # [always] — 所有判决共有字段
    # ========================================================================

    request_id: str
    """请求唯一标识，贯穿整个校验流水线"""

    timestamp_iso8601: str
    """校验完成时间戳（ISO 8601）"""

    verdict: Verdict
    """路由决策判决"""

    overall_confidence: float
    """整体置信度 [0, 1]。计算方式: ∏(L0.confidence × L1.confidence × L2.confidence)"""

    # 三层汇总
    l0_result: LayerResult
    """L0 形态层校验结果"""

    l1_result: LayerResult
    """L1 事实层校验结果"""

    l2_result: LayerResult
    """L2 约束层校验结果"""

    # 版本快照
    version_info: VersionInfo
    """校验配置版本快照，确保输出可复现"""

    # ========================================================================
    # [always] — 校验摘要
    # ========================================================================

    total_entities_checked: int = 0
    """被校验的实体总数"""

    total_fields_checked: int = 0
    """被校验的字段总数"""

    total_fields_passed: int = 0
    total_fields_failed: int = 0
    total_fields_warning: int = 0

    failure_summary: list[str] = field(default_factory=list)
    """所有失败项的简要描述（跨层汇总），如 ["H-003 battery_insufficient", "S-012 no_fly_zone"]"""

    # ========================================================================
    # [conditional] — PASS / PASSED_WITH_WARNING
    # ========================================================================

    standardized_params: Optional[StandardizedParams] = None
    """标准化可执行参数。仅在 PASS 或 PASSED_WITH_WARNING 时非 None。
    下游可直接使用此结构下发飞行任务。"""

    # ========================================================================
    # [conditional] — CLARIFY
    # ========================================================================

    clarification: Optional[ClarificationRequest] = None
    """反问请求。仅在 CLARIFY 时非 None。"""

    # ========================================================================
    # [conditional] — ESCALATED
    # ========================================================================

    escalation: Optional[EscalationDetail] = None
    """转人工详情。仅在 ESCALATED 时非 None。"""

    # ========================================================================
    # [conditional] — REJECTED
    # ========================================================================

    rejection: Optional[RejectionDetail] = None
    """阻断详情。仅在 REJECTED 时非 None。"""

    # ========================================================================
    # [debug/audit] — 仅在调试/审计模式下产出
    # ========================================================================

    entity_validations: list[EntityValidation] = field(default_factory=list)
    """逐实体校验详情（EGA claim-level verdicts）。
    生产环境可能为空列表以减少负载；调试/审计模式包含完整数据。"""

    audit_trail: Optional[AuditTrail] = None
    """完整审计追踪。为 None 表示未启用审计模式。"""

    raw_input: Optional[dict[str, Any]] = None
    """原始 LLM 输出（用于事后取证/回归测试）。为 None 表示未保留。"""

    groundlens_geometric_scores: Optional[dict[str, Any]] = None
    """groundlens 几何分数（L2 空间计算的中间输出）。
    仅调试模式。包含 SGI/DGI 中间值。"""

    # ========================================================================
    # 便捷方法
    # ========================================================================

    @property
    def is_actionable(self) -> bool:
        """下游是否可以执行（PASS 或 PASSED_WITH_WARNING）。"""
        return self.verdict in (Verdict.PASS, Verdict.PASSED_WITH_WARNING)

    @property
    def needs_human(self) -> bool:
        """是否需要人工介入（CLARIFY 或 ESCALATED 或 REJECTED）。"""
        return self.verdict in (Verdict.CLARIFY, Verdict.ESCALATED, Verdict.REJECTED)

    @property
    def accepted_entities(self) -> list[EntityValidation]:
        """EGA 模式: 被接受的实体列表。"""
        return [e for e in self.entity_validations if e.accepted]

    @property
    def rejected_entities(self) -> list[EntityValidation]:
        """EGA 模式: 被拒绝的实体列表。"""
        return [e for e in self.entity_validations if not e.accepted]

    @property
    def layer_verdicts(self) -> dict[Layer, bool]:
        """三层校验通过/失败字典。"""
        return {
            Layer.L0: self.l0_result.passed,
            Layer.L1: self.l1_result.passed,
            Layer.L2: self.l2_result.passed,
        }

    @property
    def blocked_at_layer(self) -> Optional[Layer]:
        """流水线在哪一层被阻断。None 表示跑完了全部三层。"""
        for layer_result in (self.l0_result, self.l1_result, self.l2_result):
            if layer_result.early_exit:
                return layer_result.layer
        return None

    def to_summary_dict(self) -> dict[str, Any]:
        """产出轻量摘要字典（适合日志/监控）。不包含 debug_only 字段。"""
        result: dict[str, Any] = {
            "request_id": self.request_id,
            "timestamp": self.timestamp_iso8601,
            "verdict": self.verdict.value,
            "overall_confidence": round(self.overall_confidence, 4),
            "layers": {
                "L0": {"passed": self.l0_result.passed, "failed": self.l0_result.checks_failed},
                "L1": {"passed": self.l1_result.passed, "failed": self.l1_result.checks_failed},
                "L2": {"passed": self.l2_result.passed, "failed": self.l2_result.checks_failed},
            },
            "total_checks": self.total_fields_checked,
            "passed": self.total_fields_passed,
            "failed": self.total_fields_failed,
            "warnings": self.total_fields_warning,
        }
        if self.failure_summary:
            result["failures"] = self.failure_summary
        if self.clarification is not None:
            result["clarification"] = {
                "type": self.clarification.clarification_type.value,
                "text": self.clarification.natural_language,
                "option_count": len(self.clarification.options),
            }
        if self.standardized_params is not None:
            result["standardized_params"] = {
                "entity_count": len(self.standardized_params.entities),
                "task_param_keys": list(self.standardized_params.task_params.keys()),
                "coordinate_system": self.standardized_params.coordinate_system,
                "defaults_applied": len(self.standardized_params.filled_defaults),
                "warning_count": len(self.standardized_params.warnings),
            }
        return result


# ============================================================================
# 设计决策记录 (ADR)
# ============================================================================
# 以下为关键设计决策的说明，不出现在运行时输出中。

"""
## ADR-001: 置信度分解粒度
决策: 字段级置信度 + 实体级置信度 + 整体置信度，三层递进。
理由: 下游需要不同粒度的置信度做不同决策:
  - MCP 控制服务: 关注整体置信度（决定是否自动执行）
  - 语音助手: 关注实体级置信度（决定反问措辞中的置信度数值）
  - 调试: 关注字段级置信度（定位模型薄弱点）

## ADR-002: CLARIFY 的双模设计
决策: ClarificationRequest 同时包含 natural_language 和 options。
理由: 语音助手用 NL 文本直接 TTS，GUI 用 options 渲染按钮。
  两者必须同时存在以保证跨渠道一致性（不会出现语音说的选项和屏幕按钮不同）。

## ADR-003: EGA adapter 模式
决策: 不创建独立的 EGA adapter 输出格式，而是通过 partial_params (EscalationDetail)
  和 entity_validations 的 accepted/rejected 字段实现逐 claim 放行。
理由: 统一的 canonical form 减少下游适配成本。

## ADR-004: 审计粒度
决策: 规则级 (RuleTrace)，不是代码行级。
理由: 代码行级审计过于昂贵（性能+存储），规则级足够定位问题。
  每条 RuleTrace 包含 input_values 快照，可完整复现规则评估。

## ADR-005: 确定性保证
决策: version_info 始终包含，kb_snapshot_id 作为可选字段。
  当 kb_snapshot_id 非 None + 同一输入 → 保证输出一致。
  当 kb_snapshot_id 为 None → 使用实时 KB，不保证可复现（但规则版本仍锁定）。
  置信度分数为 float，理论上有 IEEE 754 精度问题，但实际场景下可忽略。

## ADR-006: 标准化参数的可选性
决策: StandardizedParams.task_params 使用 dict[str, Any] 而非强类型。
理由: 不同下游对任务参数的需求不同（MCP 控制服务 vs 调度系统 vs 语音确认）。
  强类型会过度耦合。下游可用 JSON Schema 或 Pydantic 模型自行校验 task_params。

## ADR-007: TOCTOU 保护
决策: audit_trail 包含 toctou_guard_passed 标志。
理由: 校验和下发之间存在竞态窗口（KB 状态可能变化）。
  toctou_guard_passed=False 时，下游应重新运行校验而非使用当前输出。
  实现方案: 校验开始时记录 KB snapshot 序列号，结束时比对。
"""
