---
name: project-scope-discussion
description: 项目范围讨论记录 — 系统边界、关键架构决策、待讨论事项
metadata:
  type: project
---

# 项目范围讨论

## 已废弃

- 旧需求文档 `需求文档-语义解析可信度校验系统.md` 已于 2026-07-24 删除
- 旧文档错误：将场景错定为航运（实为无人机智能巡检）、过度耦合 LLM 模块、包含"意图"等 LLM 内部概念

## 核心定位

构建一个**平台级 LLM 输出校验中间件**，位于 LLM 模块和业务执行层之间。

- **模块无关**：不针对任何特定 LLM 模块（M01/chat_and_query/IntentAgent/PHM）
- **场景特定**：针对无人机智能巡检领域（实体类型：DEVICE/ROUTE/AIRPORT/MISSION_ZONE/PERSONNEL/SENSOR/PAYLOAD/ALGORITHM/TASK）
- **框架可复用**：采纳 gateframe/groundlens/EGA 等开源项目的架构模式，适配到无人机领域

## 已验证的关键架构决策

1. 校验的是输出值(values)和约束(constraints)，不是意图(intent)
2. 五层检测 → 三层检测 + 一路由：L0(形态)+L1(事实)+L2(约束)+路由决策层
3. L2 跨参数组合约束是本项目最独特的贡献（开源生态空白）
4. 数据隐私硬约束：调度指令不得发送至外部 API（嵌入模型必须本地部署）

## 下一步待讨论

1. 系统边界与输入契约
2. 输出契约与路由决策
3. 内部统一 Schema
4. 校验管道设计
5. 与现有系统的集成架构
