---
name: input-output-contract
description: 校验中间件的输入/输出数据结构契约，经多 Agent 讨论确认
metadata:
  type: project
---

# 校验中间件输入/输出契约

## 设计原则

1. **校验的是输出值(values)和约束(constraints)**，不是意图(intent)
2. **模块无关**：输入不包含 source_module，不依赖 LLM 模块身份
3. **零信任**：校验系统自己判断需要触发哪些规则，不依赖上游告知"操作类型"
4. **LLM 内部信息（model_name/prompt/tokens）绝对不进入输入**
5. **同一输入 + 同一 KB 状态 → 输出完全一致**（version_info 保证可复现）

## 输入结构 — ValidationInput

```
ValidationInput
├─ raw_user_text: str              ← [必须] L0注入检测 + L1虚假实体检测的对照基准
├─ entities: list[EntityRef]       ← [必须] LLM解析出的实体引用列表
│   ├─ type: EntityType            ← DEVICE|ROUTE|ZONE|AIRPORT|PERSONNEL|SENSOR|PAYLOAD|ALGORITHM|TASK|WAYPOINT|COMPONENT
│   ├─ value: str                  ← 实体标识符（如 "UAV-003"）
│   ├─ confidence: float           ← LLM对该实体的置信度 [0.0, 1.0]
│   ├─ raw_mention: str            ← 原文片段，L1虚假实体检测的关键输入
│   └─ candidates: list[str]       ← [可选] LLM不确定时的消歧候选列表
├─ params: list[ParamValue]        ← [必须] LLM解析出的参数值列表
│   ├─ name: str                   ← 参数名
│   ├─ param_type: ParamType       ← INTEGER|FLOAT|STRING|BOOLEAN|ENUM|COORD_2D|COORD_3D|TIME|DURATION
│   ├─ value: any                  ← 参数值
│   ├─ confidence: float           ← LLM对该参数的置信度
│   ├─ raw_span: str               ← 原文片段
│   ├─ unit: str                   ← [可选] 单位（m/km/s/knots...）
│   ├─ bounds: (min, max)          ← [可选] 合法值域
│   ├─ required: bool              ← 是否必选（默认true）
│   └─ default_value: any          ← [可选] 缺失时的默认值
├─ session_id: str                 ← [必须] 时空冲突检测
├─ timestamp: datetime             ← [必须] 时间基准
├─ device_sn: str                  ← [必须] 设备上下文
├─ user_id: str                    ← [可选] 权限校验
├─ user_role: str                  ← [可选] 角色校验
├─ conversation_context: list      ← [可选] 上下文污染检测
├─ task_id: str                    ← [可选] 已有任务引用
└─ priority: int                   ← [可选] 冲突仲裁
```

### 明确不进入输入的字段

- model_name, model_version, prompt_template, token_count, logprobs（LLM内部机制）
- source_module（模块无关原则，V2如有跨模块矛盾检测需求再加）
- operation_type / intent（由校验系统根据输入内容自行判断触发哪些规则）
- raw_llm_response_text（adapter已标准化，原始JSON最多作为可选诊断字段）

## 输出结构 — ValidationOutput

```
ValidationOutput
├─ request_id: str                 ← [always] 请求标识
├─ timestamp_iso8601: str          ← [always]
├─ verdict: Verdict                ← [always] PASS|PASSED_WITH_WARNING|CLARIFY|ESCALATED|REJECTED
├─ overall_confidence: float       ← [always] 综合置信度 [0.0, 1.0]
├─ l0_result: LayerResult          ← [always] 形态层结果
├─ l1_result: LayerResult          ← [always] 事实层结果
├─ l2_result: LayerResult          ← [always] 约束层结果
├─ version_info: VersionInfo       ← [always] 规则版本+KB版本，保证可复现
├─ standardized_params             ← [conditional] PASS/PASSED_WITH_WARNING时产出
│   ├─ entities: dict              ← 规范化的实体引用（canonical_id已确认）
│   ├─ waypoints: list[Waypoint]   ← 坐标已统一WGS84
│   ├─ schedule: TimeWindow        ← 时间已标准化ISO8601
│   └─ filled_defaults: list       ← 默认值填充记录（透明追溯）
├─ clarification                   ← [conditional] CLARIFY时产出
│   ├─ natural_language: str       ← TTS可读的反问文本
│   ├─ options: list[ClarificationOption] ← UI可渲染的按钮选项
│   └─ clarification_type: enum    ← AMBIGUOUS_ENTITY|MISSING_CRITICAL|CONFLICTING_CONSTRAINT
├─ escalation                      ← [conditional] ESCALATED时产出
├─ rejection                       ← [conditional] REJECTED时产出
├─ entity_validations: list        ← [debug] 逐字段校验详情
│   ├─ field_validations: list     ← gateframe模式：passed/failure_mode/confidence/rule_id/evidence/layer
│   ├─ accepted_entities: list     ← EGA模式：可信实体
│   ├─ rejected_entities: list     ← EGA模式：不可信实体
│   └─ hallucination_flags: list   ← groundlens模式：幻觉标记
└─ audit_trail: list[RuleTrace]    ← [debug] 逐规则审计（含每层耗时μs）
```

### 置信度门控

- >= 0.85 → PASS（自动执行）
- 0.70-0.85 → PASSED_WITH_WARNING
- 0.50-0.69 → CLARIFY（反问确认）
- 0.30-0.49 → ESCALATED（转人工）
- < 0.30 → REJECTED

## 对齐的开源模式

- gateframe: ValidationResult { passed, failure_mode, confidence, rule_name, evidence, layer }
- groundlens: Audit Packet { geometric_scores, rule_violations, hallucination_flags }
- EGA: { accepted_claims, rejected_claims, per_claim_verdicts }
