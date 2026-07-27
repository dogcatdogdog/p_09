---
name: failure-mode-taxonomy
description: 经过四轮多 Agent 审查后的 LLM 输出失败模式分层定义（L0-L2 检测层 + 路由决策层）
metadata:
  type: project
---

# LLM 输出失败模式分层定义

## 概述

失败模式按"判定方式"分为三层检测 + 一个路由决策层。核心原则：**校验的是输出值(values)和约束(constraints)，不是意图(intent)**。

## L0 — 形态层（Morphological）

纯形式逻辑，不进外部系统，O(1)。

- JSON 不合法 / 截断（max_tokens 截断导致结构不完整）
- Schema 违规（字段缺失、类型错误、重复生成、格式漂移）
- Prompt Injection（含越狱/指令覆盖）

## L1 — 事实层（Factual）

KB 查询 + 字符串匹配，有确定性答案。

- 实体不存在（含幻觉实体拼接：将两个真实实体拼为一个不存在的）
- 实体不可用（维修中/退役/离线）— 与"不存在"合并为一个校验器，一次 DB 查询
- 实体模糊匹配（精确匹配失败 → pg_trgm/Levenshtein → 候选列表 + 降置信度）
- 值域越界（单参数独立硬约束，如 altitude > 120m）
- 上下文污染（上轮对话的实体错误延续到当前指令）
- 虚假实体（LLM 输出了无原文支撑的实体）

## L2 — 约束层（Constraint）

规则引擎 + 空间计算，跨参数组合校验。

- 能力-任务匹配（航程含 RTH 返航裕度、环境降额、电池 SOH + 电芯异常）
- 载荷-设备-固件兼容性矩阵
- 时空冲突（同一设备多任务、多设备空域冲突）
- 引用不一致（name ↔ code 交叉校验，属于 L2 不是 L1）
- 地理/法规（禁飞区、坐标系混淆 WGS84/GCJ-02/BD-09、通信链路盲区、隐式 BVLOS、CAAC 合规）
- 安全关键（紧急关键词漏检、避障能力 vs 环境匹配、RTK 精度可用性）

## 路由决策层（Decision Router）

- 失败模式 → 处置：HARD_FAIL→REJECT, SOFT_FAIL→WARNING, RETRY→重生成, SILENT_FAIL→告警+人工
- 缺失参数决策（必选→REJECT, 可选+默认值→填充, 可选+安全关键→CLARIFY）
- 部分放行模式（EGA adapter 模式：可信字段放行 + 不可信字段隔离）
- 置信度门控（>=0.85 PASS, 0.70-0.85 WARNING, 0.50-0.69 CLARIFY, 0.30-0.49 ESCALATED, <0.30 REJECTED）

## 横切能力

- 置信度校准（Temperature Scaling / Isotonic Regression）
- 跨步骤置信度传播（gateframe WorkflowContext）
- 逐字段审计（groundlens Audit Packet + EGA per-unit records）
- 失败模式自动分类（FailureTaxonomist）
- 每层能力边界自声明（groundlens CapabilityDeclaration）
- TOCTOU 保护（校验-下发间的乐观锁）

## 从开源项目采纳的模式

- gateframe: 四失败模式 + WorkflowContext
- groundlens: SGI/DGI 实体接地 + CapabilityDeclaration
- EGA: 逐声称校验 + strict vs adapter 双模式
- Instructor: retry-with-feedback（校验失败→LLM 重生成）
- llm-guard-kit: FailureTaxonomist + A2ATrustObject + SelfHealer
- SAGE-LLM: Fuzzy CBF 物理安全约束（远期）

## 关键设计决策

1. L3（语义层）被溶解：实体消歧→L1，时间规范化→预处理，歧义澄清→路由层
2. L4（缺失层）被溶解：字段完整性→L0，处置决策→路由层
3. L2 是本项目最独特的贡献——所有开源项目都没有原生跨参数组合约束引擎
4. 三个最危险的遗漏（需在需求中明确标注）：RTH 返航电量建模、多机空域冲突检测（需跨请求架构）、通信链路丢失检测
