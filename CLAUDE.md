# CLAUDE.md — LLM 输出校验中间件

## 项目概述

无人机智能巡检系统中的**平台级 LLM 输出校验中间件**。位于 LLM 模块和业务执行层（MCP 控制服务）之间，对 LLM 解析的结构化参数进行可信度校验与标准化规整。

### 核心原则

- **模块无关**：不针对任何特定 LLM 模块，通用输入接口
- **校验的是输出值(values)和约束(constraints)**，不是意图(intent)
- **零信任**：不信任上游 LLM 输出的任何字段
- **独立项目**：测试基于 mock 数据，不依赖外部 LLM 模块

## 项目文档

| 文档 | 路径 | 说明 |
|------|------|------|
| SRS V2.1 | `docs/需求文档-LLM输出校验中间件.md` | 正式需求规格说明书 |
| KB Schema | `docs/kb-database-schema.sql` | 19 张表完整 DDL |
| 参考文档 | `docs/reference/` | 设计讨论参考（00-05） |
| 输出结构 | `src/validation_output.py` | ValidationOutput 数据结构定义 |
| 原始需求 | `need.txt` | 课题背景原始描述 |

## 架构概要

```
输入(ValidationInput) → L0形态(5ms) → L1事实(30ms) → L2约束(200ms) → 路由决策 → 输出(ValidationOutput)

L0: Schema校验 + 类型检查 + 注入检测（纯形式逻辑）
L1: 实体存在性/可用性 + 模糊匹配(Levenshtein) + 值域越界 + 虚假实体检测
L2: 跨参数组合约束（航程+RTH、载荷重量、禁飞区等18条规则）
路由: PASS / PASSED_WITH_WARNING / CLARIFY / ESCALATED / REJECTED
```

## 技术选型

- **规则引擎**: Python 原生函数 + 装饰器注册（MVP）
- **KB**: SQLite + FAISS（MVP）→ PostgreSQL + PostGIS + pgvector（完整版）
- **嵌入模型**: BGE-M3（本地部署，1024 维）
- **集成方式**: Python library，函数调用（MVP）→ 独立服务（完整版）
- **参考项目**: guardrails-ai (~6k★), Instructor (~8k★), NeMo Guardrails (~4k★)

## MVP 范围

- L0 + L1(精确+模糊) + L2(3条核心规则) + 路由决策
- SQLite KB + FAISS 内存索引
- BGE-M3 进程内加载
- 3 条规则: H-PHY-001(航程+RTH), H-PHY-003(载荷重量), H-SPA-001(禁飞区)
- Mock 数据测试

## 工作流约定

### 顶层原则

1. **每个任务启动前先 Plan**：复杂任务必须先出方案，经确认后再执行
2. **验证优先**：任何输出必须有验证步骤——测试、交叉审查、对抗验证
3. **结构化输出**：分析结果用表格/Markdown 组织，验收标准量化
4. **一次只做一件事**：每个 Agent 只分配一个明确、边界清晰的任务

### 审查模板

代码/文档完成后，启动多维审查：
```
视角1: 正确性——逻辑有没有矛盾？边界情况有没有遗漏？
视角2: 质量——有没有更简洁/高效的写法？命名是否清晰？
视角3: 安全/健壮性——输入异常时怎么处理？
```

## 领域约束

- **数据隐私硬约束**：调度指令不得发送至外部 API，嵌入模型必须本地部署
- **零信任假设**：上游 NLP 输出不可无条件信任
- **无人机领域**：实体类型包括 DEVICE/ROUTE/MISSION_ZONE/AIRPORT/PERSONNEL/SENSOR/PAYLOAD/ALGORITHM/TASK/NO_FLY_ZONE
- **安全关键**：限高 120m AGL、禁飞区、电池 RTH 裕度、BVLOS 合规、CAAC 资质
