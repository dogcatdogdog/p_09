---
name: architecture-design
description: 校验中间件完整架构设计（经三轮多 Agent 讨论 + 三 Agent 审计修正）
metadata:
  type: project
---

# 校验中间件架构设计 V1

## 参考的生产级项目

| 项目 | Stars | 借鉴内容 |
|------|-------|---------|
| guardrails-ai | ~6k | Validator 接口模式、ValidationOutcome、独立服务部署 |
| Instructor | ~8k | Pydantic context 传递 KB 数据、Tenacity 条件重试 |
| NeMo Guardrails | ~4k | IORails 分层概念、层内并行执行 |

说明：gateframe/groundlens/EGA 为学术项目（低 star），仅作设计灵感，不作为主要参考。

## 整体架构

```
LLM 模块 (Python)                  校验中间件
┌────────────────────┐            ┌──────────────────────────────┐
│ intent_agent       │            │ Orchestrator                 │
│   .process()       │            │                              │
│        ↓           │            │ L0 串行 (< 5ms):             │
│ Adapter.to_        │──函数调用→ │  Schema + Type + Injection   │
│ validation_input   │            │  失败 → REJECT (短路)         │
│        ↓           │            │                              │
│ result =           │            │ L1 按实体并行 (< 30ms):       │
│   validate()       │←──返回──── │  EntityExist × N             │
│        ↓           │            │  区分:                       │
│ if PASS: 执行      │            │   HARD_FAIL → REJECT (短路)   │
│ if CLARIFY: 反问   │            │   SOFT_FAIL → 降置信度 + 继续  │
│ if REJECTED: 阻断  │            │                              │
│ if ESCALATED: 转人工│           │ L2 按规则并行 (< 200ms):       │
└────────────────────┘            │  CrossParamRules +           │
                                  │  GeoConstraint +             │
                                  │  RegulationCompliance        │
                                  │  失败 → ESCALATE              │
                                  │                              │
                                  │ 路由决策:                     │
                                  │  PASS / PASSED_WITH_WARNING  │
                                  │  / CLARIFY / ESCALATED       │
                                  │  / REJECTED                  │
                                  │                              │
                                  │ KB: SQLite (MVP)             │
                                  │ 嵌入: BGE-M3 进程内           │
                                  │ 规则: Python 函数 (MVP)       │
                                  └──────────────────────────────┘
```

## 三层校验管道

### L0 — 形态层 (串行, < 5ms)
- SchemaFormatValidator: JSON Schema 合规
- TypeConstraintValidator: 字段类型检查
- RequiredFieldValidator: 必填字段存在性
- 失败策略: SHORT_CIRCUIT → 直接 REJECT

### L1 — 事实层 (按实体并行, < 30ms)
- EntityExistValidator: KB 精确匹配 + 模糊匹配(Levenshtein)
- 失败策略:
  - HARD_FAIL (关键实体不存在/值域越界)→ REJECT (短路)
  - SOFT_FAIL (模糊匹配/非关键实体缺失) → 降置信度 + CONTINUE

### L2 — 约束层 (按规则并行, < 200ms)
- CrossParamRuleValidator: 设备航程vs航线长度、电池vs任务功耗等
- GeoConstraintValidator: 禁飞区、坐标系、BVLOS
- RegulationComplianceValidator: CAAC 合规
- 失败策略: HARD_FAIL → ESCALATED, SOFT_FAIL → WARNING

## 路由决策

| 置信度 | 判决 | 行为 |
|--------|------|------|
| >= 0.85 | PASS | 自动下发 |
| 0.70-0.85 | PASSED_WITH_WARNING | 下发 + 警告 |
| 0.50-0.69 | CLARIFY | 反问用户 |
| 0.30-0.49 | ESCALATED | 转人工 |
| < 0.30 或 HARD_FAIL | REJECTED | 阻断 |

## 审计修正的三个硬伤

1. **CrossParamRuleValidator 从 L1 移到 L2** — 跨参数规则依赖实体解析结果，不能和实体校验并行
2. **gRPC → 函数调用** — MVP 阶段同进程 import，避免 gRPC 和 HTTP 协议栈混用
3. **L1 区分 HARD_FAIL/SOFT_FAIL** — 关键实体不存在应短路 REJECT，不应盲目继续 L2

## 生产就绪性缺口 (待后续解决)

- per-validator 超时控制
- fail-closed/fail-open 降级策略定义
- Prometheus metrics + 告警规则
- KB 数据建设 (当前仅 4 个硬编码设备)
- 影子模式 → 正式拦截的灰度路径

## MVP 与完整架构的差异

| 维度 | MVP | 完整架构 |
|------|-----|---------|
| KB | SQLite + FAISS | PostgreSQL + pgvector + PostGIS |
| 集成 | 函数调用 (同进程) | HTTP/gRPC 独立服务 |
| 规则 | Python 函数 (2条核心) | JSONLogic + 规则热更新 (14+硬约束) |
| 嵌入 | BGE-M3 进程内 | BGE-M3 独立 GPU 服务 |
| 实体 | 4 设备 + 3 航线 | 9 种 × 100-300 条 |
