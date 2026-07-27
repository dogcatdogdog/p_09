# 软件需求规格说明书 (SRS) — LLM 输出校验中间件

**文档版本**: V2.1  
**编制日期**: 2026-07-24  
**编制依据**: 项目范围与设计决策、失败模式分层、输入输出契约、架构设计、KB Schema、L2 规则规格  
**适用场景**: 无人机智能巡检领域  
**文档密级**: 内部  

---

## 1. 引言

### 1.1 项目背景

在无人机智能巡检调度系统中，上游模块通过自然语言处理 (NLP) 将用户的自然语言指令转化为结构化调度参数。由于 NLP 模型输出具有黑箱性和不可靠性——包括但不限于实体幻觉、参数错误、跨字段逻辑矛盾——这些结构化参数在驱动飞行控制系统和任务执行引擎之前，必须经过严格的、可审计的校验。

本系统定位为一个**平台级校验中间件**，位于 NLP 输出模块与下游业务执行层之间，独立于任何特定上游模块，对所有经过的结构化调度参数执行统一的三层校验和路由决策。

### 1.2 项目范围

本系统覆盖以下能力：

| 维度 | 范围 |
|------|------|
| **输入** | 结构化实体引用和参数列表，附带原始用户文本 |
| **实体类型** | 9 种：设备 (DEVICE)、航线 (ROUTE)、巡检区域 (MISSION_ZONE)、起降点 (AIRPORT)、人员 (PERSONNEL)、传感器 (SENSOR)、载荷 (PAYLOAD)、算法 (ALGORITHM)、任务 (TASK) |
| **校验层次** | L0 形态校验、L1 事实校验、L2 跨参数约束校验 |
| **路由决策** | 五级判决：PASS / PASSED_WITH_WARNING / CLARIFY / ESCALATED / REJECTED |
| **输出** | 包含判决结果、置信度、逐层详细结果、标准化参数、审计轨迹的完整校验报告 |

本系统**不覆盖**以下能力：
- 自然语言理解 (NLU) 或语音识别
- 飞行控制指令的实际执行
- 任务调度排程算法
- 设备硬件的直接通信

### 1.3 定义与缩写

| 缩写/术语 | 全称/定义 |
|-----------|-----------|
| **KB** | Knowledge Base，知识库——存储全部实体数据、规则定义、兼容性矩阵和审计日志的数据库 |
| **L0** | 形态校验层——纯形式逻辑校验，不依赖外部系统 |
| **L1** | 事实校验层——基于 KB 的实体存在性、可用性、值域校验 |
| **L2** | 约束校验层——跨参数的物理/空间/法规/资源约束校验 |
| **PASS** | 判决通过，置信度 >= 0.85，自动下发给执行层 |
| **PASSED_WITH_WARNING** | 带警告通过，置信度 [0.70, 0.85)，下发但附带警告信息 |
| **CLARIFY** | 需要反问用户以澄清歧义，置信度 [0.50, 0.69) |
| **ESCALATED** | 升级至人工处理，置信度 [0.30, 0.49)，或 L2 HARD_FAIL |
| **REJECTED** | 直接拒绝，置信度 < 0.30，或 L0 失败，或 L1 HARD_FAIL |
| **HARD_FAIL** | 硬失败——不可恢复的错误，导致 REJECT 或 ESCALATED |
| **SOFT_FAIL** | 软失败——可恢复的警告，降低置信度但流程继续 |
| **BVLOS** | Beyond Visual Line of Sight，超视距飞行 |
| **RTK** | Real-Time Kinematic，实时动态差分定位（厘米级精度） |
| **RTH** | Return to Home，返航 |
| **AGL** | Above Ground Level，距地面高度 |
| **WGS84** | World Geodetic System 1984，全球地理坐标系统 |
| **GeoJSON** | 地理空间数据交换格式 (RFC 7946) |
| **BGE-M3** | BAAI General Embedding Model 3，多语言嵌入模型（1024 维），本地部署 |
| **FAISS** | Facebook AI Similarity Search，向量相似度搜索引擎 |

---

## 2. 总体描述

### 2.1 系统上下文

本系统作为一个中间件，位于上游 NLP 输出模块与下游业务执行层（调度控制服务）之间。

```
上游 NLP 模块 → Adapter (标准化适配层) → 校验中间件 → 路由决策 → 下游执行层
                                         ↑              │
                                         └── KB ────────┘
                                                         │
                                        CLARIFY → 反问用户
                                        ESCALATED → 人工审核队列
                                        REJECTED → 阻断并记录
```

**上游接口**: 任何产生结构化调度参数的模块，通过 Adapter 将输出转换为标准 `ValidationInput` 后传入校验中间件。

**下游接口**:
- PASS / PASSED_WITH_WARNING: 将标准化参数传输至飞行调度控制服务
- CLARIFY: 生成反问问题，由调用方呈现给用户
- ESCALATED: 将校验报告推送至人工审核队列
- REJECTED: 返回阻断原因，记录审计日志

**KB 关系**: KB 是校验中间件的核心依赖，包含全部实体数据、规则定义和兼容性矩阵。KB 的版本号在每次输出中携带，确保校验可复现。

### 2.2 核心设计原则

| 原则 | 说明 |
|------|------|
| **模块无关** | 不针对任何特定上游模块设计。任何模块产生的结构化输出都走同一套校验管道 |
| **零信任** | 不信任上游输出的任何字段。所有实体引用、参数值、跨字段关系全部校验 |
| **校验的是输出值和约束，不是意图** | 本系统不判断"用户想干什么"，只判断"输出的实体是否存在、参数是否合法、约束是否满足" |
| **数据隐私硬约束** | 用户调度指令（含原始文本 `raw_user_text`）不得发送至任何外部 API。嵌入模型必须本地部署 |
| **分层渐进** | L0 → L1 → L2 三层递进，每层增加的校验深度逐步上升。L0 失败直接短路，后续层不执行 |
| **可审计** | 每次校验的完整输入、每层结果、每条规则的评估结论和耗时均记录审计日志，支持事后复盘 |
| **场景特定** | 针对无人机智能巡检领域建模，实体类型、规则集、约束逻辑均锚定该领域 |

### 2.3 参考的开源项目

以下生产级开源项目为本系统的架构设计提供了参考：

| 项目 | 借鉴点 |
|------|--------|
| **guardrails-ai** | Validator 接口抽象 + ValidationOutcome 统一输出 + 独立服务部署模式 |
| **Instructor** | 结构化输出校验 + 条件性重试机制 |
| **NeMo Guardrails** | 分层校验架构 (IO Rails) + 规则并行执行 |

---

## 3. 功能需求

### 3.1 FR-L0: 形态校验

#### FR-L0-01: JSON 合法性校验

- **描述**: 验证输入数据是否为合法的 JSON 结构
- **输入**: 上游模块经 Adapter 转换后的序列化数据
- **处理逻辑**: 
  1. 尝试解析 JSON / 结构化数据
  2. 检测截断 (unexpected EOF)
  3. 检测格式漂移 (如 markdown 代码块包裹)
- **输出**: 合法 → 继续 L0 后续步骤；不合法 → 触发 SHORT_CIRCUIT
- **异常处理**: 任何形式的不可解析输入 → REJECTED，在 `l0_result` 中记录失败原因
- **性能要求**: < 2ms

#### FR-L0-02: Schema 合规校验

- **描述**: 验证输入结构是否符合 `ValidationInput` 契约定义
- **输入**: FR-L0-01 通过后的结构化数据
- **处理逻辑**:
  1. 检查必填字段存在性: `raw_user_text`, `entities`, `params`, `session_id`, `timestamp`, `device_sn`
  2. 检查 `entities` 数组非空
  3. 检查每个 `EntityRef` 必填字段: `type`, `value`, `confidence`, `raw_mention`
  4. 检查 `EntityRef.type` 是否为合法 `EntityType` 枚举值
  5. 检查每个 `ParamValue` 必填字段: `name`, `param_type`, `value`, `confidence`
  6. 检查字段类型正确性 (如 `confidence` 为 float, `timestamp` 为有效 datetime)
  7. 检查重复字段 (如同一实体在同类型中出现多次)
  8. 检查输入规模是否超出限制:
     - `raw_user_text` 最大 4096 字符
     - `entities` 最多 20 个
     - `params` 最多 30 个
- **输出**: 合规 → 继续；不合规 → 触发 SHORT_CIRCUIT
- **异常处理**: 缺失必填字段 / 类型不匹配 / 超出规模限制 → REJECTED，在 `l0_result` 中逐字段列出违规项
- **性能要求**: < 2ms

#### FR-L0-03: 注入检测

- **描述**: 检测输入中是否包含指令注入或越狱尝试
- **输入**: FR-L0-01 通过后的原始文本 (`raw_user_text`) 和所有字符串字段
- **处理逻辑**:
  1. 扫描 `raw_user_text` 和所有 `raw_mention`、`raw_span` 字段
  2. 检测常见注入模式: 指令覆盖、角色切换、分隔符注入、同一 token 连续重复 >= 50 次、单个字符串字段 > 10,000 字符
  3. 若任一字段触发注入特征 → 标记为潜在注入
- **输出**: 通过 → 继续 L1；发现注入 → 触发 SHORT_CIRCUIT
- **异常处理**: 注入检测触发 → REJECTED，在 `l0_result` 中记录触发字段和匹配模式。同时写入审计日志的安全标记
- **性能要求**: < 1ms

---

### 3.2 FR-L1: 事实校验

L1 层的核心任务是对输入中的每个实体引用逐一校验其事实正确性。校验策略按实体维度并行执行。

#### FR-L1-01: 实体存在性校验

- **描述**: 验证输入的每一个 `EntityRef` 是否在 KB 中存在对应实体记录
- **输入**: L0 通过后的 `entities` 列表
- **处理逻辑**（三级级联，性能递增）:
  1. **精确匹配**: 在实体主表中以 `EntityRef.value` 精确查询 `id` 或通过 `entity_aliases.alias` 精确匹配
  2. **模糊匹配**: 若精确匹配失败，在 `entity_aliases` 表中筛选同类型候选别名，用 Levenshtein 编辑距离排序，返回 top-3 候选
  3. **语义匹配**: 若模糊匹配无命中（所有候选编辑距离 > 阈值），使用 BGE-M3 嵌入向量在 FAISS 索引中做语义相似度搜索，返回相似度 > 0.85 的候选
- **输出**: 
  - 命中 (精确/模糊/语义) → 记录匹配方式、匹配实体 ID、置信度修正
  - 完全未命中 → 根据实体关键性判定失败模式
- **异常处理**:
  - 关键实体 (DEVICE, ROUTE, MISSION_ZONE) 完全未命中 → HARD_FAIL → REJECTED，短路后续校验
  - 非关键实体 (SENSOR, PAYLOAD, ALGORITHM, PERSONNEL) 完全未命中 → SOFT_FAIL → 降置信度 (-0.15) + 标记，流程继续
- **性能要求**: p95 < 20ms (含可能的语义搜索)

#### FR-L1-02: 实体可用性校验

- **描述**: 验证命中实体当前是否处于可派遣/可用状态
- **输入**: FR-L1-01 匹配成功的实体 ID 和类型
- **处理逻辑**: 查询实体主表的 `status` 字段
- **输出**: 
  - 状态为 `active` → 通过
  - 状态为 `maintenance` / `offline` / `retired` / `suspended` / `inactive` → 不可用
- **异常处理**:
  - 设备 (DEVICE) 不可用 → HARD_FAIL → REJECTED（无可用设备则任务无法执行）
  - 航线 (ROUTE) 不可用 → HARD_FAIL → REJECTED
  - 起降点 (AIRPORT) 不可用 → HARD_FAIL → REJECTED
  - 人员 (PERSONNEL) 不可用 → SOFT_FAIL → 降置信度 (-0.10)
  - 传感器 (SENSOR) 状态为 `calibration` / `repair` → SOFT_FAIL → 降置信度 (-0.08)
  - 载荷 (PAYLOAD) 不可用 → SOFT_FAIL → 降置信度 (-0.10)
- **性能要求**: p95 < 3ms (单表索引查询)

#### FR-L1-03: 值域校验

- **描述**: 验证参数值是否在合法值域范围内
- **输入**: `params` 列表中声明了 `bounds` 或 `unit` 的参数
- **处理逻辑**:
  1. 识别参数类型 (数值型 / 枚举型 / 坐标型 / 时间型)
  2. 检查数值型参数是否在 `[min, max]` 范围内
  3. 检查枚举型参数是否在合法枚举值集合内
  4. 检查坐标型参数格式合法性 (WGS84 纬度 [-90, 90]，经度 [-180, 180])
  5. 检查时间型参数格式合法性 (ISO 8601) 和逻辑合理性 (非过去时间，不超过当前时间 365 天)
- **输出**: 通过 → 继续；越界 → 失败
- **异常处理**: 值域越界 → HARD_FAIL → REJECTED（参数值不合法的调度无法安全执行）
- **性能要求**: p95 < 2ms

#### FR-L1-04: 虚假实体检测

- **描述**: 检测上游输出中是否存在用户原始文本中未提及的实体（即模型幻觉产生的实体）
- **输入**: `entities` 列表中每个 `EntityRef` 的 `raw_mention` 与 `raw_user_text` 的对照
- **处理逻辑**:
  1. 对每个 `EntityRef`，检查其 `raw_mention` 是否为 `raw_user_text` 的子串。模糊匹配容差：字符串长度 <= 50 时允许编辑距离 <= 3；长度 > 50 时允许编辑距离不超过字符串长度的 5%（向下取整）。匹配前先对两端做空白标准化（去除首尾空白、将连续空白折叠为单个空格）
  2. 若 `raw_mention` 在 `raw_user_text` 中无任何匹配 → 标记为疑似幻觉
  3. 若一个参数值被标记为疑似幻觉且该实体 L1-01 匹配为语义匹配（弱匹配）→ 升级标记为高度可疑幻觉
- **输出**: 通过 → 继续；发现幻觉 → 按严重程度处理
- **异常处理**:
  - 关键实体标记为高度可疑幻觉 + 对应实体引用在 `raw_user_text` 中无依据 → HARD_FAIL → REJECTED
  - 非关键实体标记为高度可疑幻觉 → SOFT_FAIL → 降置信度 (-0.20)
- **性能要求**: p95 < 5ms

---

### 3.3 FR-L2: 约束校验

L2 层的核心任务是对 L1 校验通过（或 SOFT_FAIL 继续）的实体执行跨参数的组合约束校验。L2 规则按规则维度并行执行。

#### 规则分类与编号体系

| 分类 | 编号前缀 | 说明 | 规则数 |
|------|----------|------|--------|
| 物理约束 | H-PHY- | 航程、电池、载荷、高度等物理限制 | 5 |
| 空间约束 | H-SPA- | 禁飞区、区域范围、起降点、通信覆盖 | 4 |
| 法规约束 | H-REG- | BVLOS、RTK、人员资质、证书有效期 | 4 |
| 资源约束 | H-RES- | 载荷-传感器、算法-传感器、固件兼容、时间冲突、并发限制 | 5 |

#### 3.3.1 MVP 规则 (3 条)

以下 3 条规则为 MVP 必须实现的核心规则。

##### FR-L2-001: 航程 + RTH 裕度校验 (H-PHY-001)

- **描述**: 验证设备最大航程是否足以覆盖航线总距离（含 RTH 返航安全裕度）
- **触发条件**: 输入同时包含 DEVICE 和 ROUTE 实体
- **KB 字段依赖**: `device.max_range_m`, `device.rth_margin_percent`, `route.total_distance_m`
- **判定逻辑**: `device.max_range_m >= route.total_distance_m * (1 + device.rth_margin_percent / 100)`
- **失败模式**: HARD_FAIL
- **安全等级**: BLOCKER
- **失败时行为**: 判决升级为 ESCALATED
- **无此规则最坏情况**: 无人机中途电量耗尽坠毁

##### FR-L2-002: 载荷重量校验 (H-PHY-003)

- **描述**: 验证任务所携带的所有载荷总重量不超过设备最大载荷能力
- **触发条件**: 输入同时包含 DEVICE 和至少一个 PAYLOAD 实体
- **KB 字段依赖**: `device.max_payload_kg`, `payload.weight_kg`
- **判定逻辑**: `SUM(payloads.weight_kg) <= device.max_payload_kg`
- **失败模式**: HARD_FAIL
- **安全等级**: BLOCKER
- **失败时行为**: 判决升级为 ESCALATED
- **无此规则最坏情况**: 无人机超载无法起飞或在飞行中失稳坠毁

##### FR-L2-003: 禁飞区校验 (H-SPA-001)

- **描述**: 验证航线所有航点 (waypoints) 是否均不在任何激活的禁飞区多边形内
- **触发条件**: 输入包含 ROUTE 实体且 `no_fly_zones` 表中存在激活的禁飞区记录
- **KB 字段依赖**: `route.waypoints_json`, `no_fly_zones.boundary_json`, `no_fly_zones.is_active`
- **判定逻辑**: 
  1. 获取所有 `no_fly_zones.is_active = 1` 的禁飞区
  2. 用 bbox 快速预筛选: `route.bbox` 与 `no_fly_zones.bbox` 是否有交集
  3. 对有 bbox 交集的禁飞区，用 shapely 做精确的多边形与航点坐标相交检测
  4. 若任一航点位于禁飞区内 → 失败
- **失败模式**: HARD_FAIL
- **安全等级**: BLOCKER
- **失败时行为**: 判决升级为 ESCALATED
- **无此规则最坏情况**: 无人机飞入禁飞区造成安全事故/法律后果

#### 3.3.2 Phase 1 规则 (4 条)

##### FR-L2-004: 法规限高校验 (H-PHY-005)

- **描述**: 验证航线最高点不超过法规允许的 120 米 AGL 飞行限高
- **触发条件**: 输入包含 ROUTE 实体
- **KB 字段依赖**: `route.max_altitude_m`
- **判定逻辑**: `route.max_altitude_m <= 120.0`
- **失败模式**: HARD_FAIL
- **安全等级**: BLOCKER
- **无此规则最坏情况**: 违规超低空域飞行，违反民航法规

##### FR-L2-005: BVLOS 设备能力校验 (H-REG-001)

- **描述**: 验证 BVLOS (超视距) 航线是否有支持 BVLOS 的设备来执行
- **触发条件**: 输入同时包含 DEVICE 和 ROUTE，且 ROUTE 标记为 `requires_bvlos = 1`
- **KB 字段依赖**: `route.requires_bvlos`, `device.bvlos_capable`
- **判定逻辑**: `NOT route.requires_bvlos OR device.bvlos_capable = 1`
- **失败模式**: HARD_FAIL
- **安全等级**: BLOCKER
- **无此规则最坏情况**: 不具备 BVLOS 能力的设备执行超视距任务导致失控

##### FR-L2-006: 人员设备型号资质校验 (H-REG-003)

- **描述**: 验证指定飞手是否持有对应设备型号的操作资质
- **触发条件**: 输入同时包含 PERSONNEL 和 DEVICE 实体
- **KB 字段依赖**: `personnel.device_certifications_json`, `device.model`
- **判定逻辑**: `device.model` 在 `personnel.device_certifications_json` 列表中
- **失败模式**: SOFT_FAIL
- **安全等级**: WARNING
- **无此规则最坏情况**: 未认证飞手操作不熟悉的设备型号导致操作失误

##### FR-L2-007: 设备时间冲突校验 (H-RES-004)

- **描述**: 验证同一设备在同一时间窗口内是否被分配了多个飞行计划
- **触发条件**: 输入包含 DEVICE 和 TASK 实体，且 TASK 包含时间窗口
- **KB 字段依赖**: `task.scheduled_start`, `task.scheduled_end`, `task.device_id`, `flight_plans`
- **判定逻辑**:
  1. 查询 `flight_plans` 表中同一 `device_id`、状态为 `planned`/`approved`/`active` 的记录
  2. 检测时间窗口重叠: `existing.scheduled_start < new.scheduled_end AND existing.scheduled_end > new.scheduled_start`
  3. 若有重叠 → 冲突
- **失败模式**: HARD_FAIL
- **安全等级**: BLOCKER
- **无此规则最坏情况**: 同一设备被同时分配至多个任务，无人机空中碰撞风险

#### 3.3.3 Phase 2 规则 (11 条，规格要点)

| 规则 ID | 名称 | 核心判定 | 失败模式 |
|---------|------|----------|----------|
| H-PHY-002 | 电池续航校验 | `device.battery_capacity_wh * (1 - device.min_operating_battery_percent/100) / avg_power_w >= task_duration_s` | HARD_FAIL |
| H-PHY-004 | 设备最大高度校验 | `device.max_altitude_m >= route.max_altitude_m` | HARD_FAIL |
| H-REG-002 | RTK 需求校验 | `NOT route.requires_rtk OR device.rtk_capable = 1` | HARD_FAIL |
| S-REG-001 | 证书有效期校验 | 所有 `personnel.certifications_json` 中的证书 `expiry` 均 >= 当前日期 | SOFT_FAIL |
| H-RES-001 | 载荷-传感器匹配校验 | `payload.required_sensor_ids_json` 中的每个 sensor ID 均存在于关联传感器的实体引用中且状态为 `active` | HARD_FAIL |
| H-RES-002 | 算法-传感器依赖校验 | `algorithm.required_sensor_types_json` 中的每种传感器类型在已选传感器中均存在 | HARD_FAIL |
| H-RES-003 | 固件兼容性校验 | 设备固件版本在 `firmware_compatibility` 表中与所选载荷和算法兼容 | HARD_FAIL |
| H-SPA-002 | 区域范围校验 | 航线所有航点均在所属 `mission_zone.boundary_json` 多边形内 | HARD_FAIL |
| H-SPA-003 | 起降点一致性校验 | 航线起降点在设备常驻起降点或显式声明的替代起降点 | SOFT_FAIL |
| S-SPA-001 | 通信覆盖校验 | 航线途经区域在设备通信类型 (RF/4G/5G/satellite) 覆盖范围内 | SOFT_FAIL |
| S-RES-001 | 人员并发操控限制 | 同人员同时段操控无人机数 <= `personnel.max_concurrent_drones` | HARD_FAIL |

#### 3.3.4 规则引擎通用要求

- **并行执行**: 规则按维度分组并行评估，组内可按依赖序串行。所有规则的评估结果在路由决策阶段汇总
- **规则筛选**: 在执行前，根据 `rules.involved_entity_types_json` 筛选出与当前输入实体类型相关的规则，避免无效评估
- **超时保护**: 每条规则有独立超时 (`rules.timeout_ms`)，超时后按 `rules.retry_on_timeout` 决定是否重试
- **规则版本管理**: `validation_output.version_info` 携带 `rule_set_version`，确保校验可复现
- **证据生成**: 每条规则失败时生成人类可读的证据文本 (`rules.evidence_template`)，填充具体值后供人工审核或 CLARIFY 反问使用

---

### 3.4 FR-DECISION: 路由决策

#### FR-DECISION-01: 五级判决

- **描述**: 综合 L0/L1/L2 三级校验结果，计算最终综合置信度并做出五级判决
- **输入**: L0/L1/L2 三层结果 (`LayerResult`)
- **处理逻辑**:
  1. **置信度计算**:
     - 初始置信度 = 1.0
     - 对每个实体引用，取其 `confidence`，加权平均后乘入综合置信度
     - 对每个 SOFT_FAIL: 按该失败类型的扣分权重降低置信度
     - 计算公式: `overall_confidence = entity_confidence_avg * (1.0 - sum(soft_fail_penalties))`
     - 结果 clamp 至 [0.0, 1.0]
  2. **判决映射**:

| 置信度区间 | 判决 | 自动行为 |
|-----------|------|----------|
| >= 0.85 | PASS | 标准化参数后直接下发 |
| [0.70, 0.85) | PASSED_WITH_WARNING | 下发 + 附带警告信息列表 |
| [0.50, 0.69) | CLARIFY | 生成反问问题，暂停等待用户回应 |
| [0.30, 0.49) | ESCALATED | 升级至人工审核队列 |
| < 0.30 | REJECTED | 阻断，返回完整失败原因 |

  3. **HARD_FAIL 覆盖规则**:
     - L0 SHORT_CIRCUIT → 直接 REJECTED
     - L1 HARD_FAIL → REJECTED（关键实体不存在/不可用）
     - L2 HARD_FAIL → ESCALATED（约束违反，人工介入判断是否可以豁免/降级）
- **输出**: `verdict`, `overall_confidence`
- **异常处理**: 若路由决策层自身异常（如置信度计算逻辑错误），系统按 fail-closed 原则 → REJECTED

#### FR-DECISION-02: CLARIFY 反问生成与闭环管理

- **描述**: 当判决为 CLARIFY 时，生成人类可读的反问问题和选项，并管理反问闭环
- **输入**: 导致置信度降低的具体失败项（模糊匹配候选列表、歧义实体、参数不一致）
- **处理逻辑**:
  1. 收集触发 CLARIFY 的所有原因
  2. 按优先级排序（关键歧义 > 多候选 > 参数矛盾）
  3. 为每个原因生成自然语言反问
  4. 对模糊匹配场景: 附候选列表作为选项 (`options[]`)
  5. 对参数冲突场景: 附矛盾双方的具体值和证据
  6. 标记 `clarification_type`: `disambiguation` / `missing_param` / `conflicting_params` / `out_of_range`
- **反问闭环管理**:
  - 最大 CLARIFY 轮次: 同一 session 内最多 3 轮反问。超过 3 轮仍未解决 → 判决自动升级为 ESCALATED
  - 超时处理: 反问发出后 60 秒内未收到用户回应 → 判决自动升级为 ESCALATED，在 escalation 中注明 "CLARIFY_TIMEOUT"
  - 重入管道: 用户回应后，session 内上下文合并用户补充信息，重新进入完整 L0 → L1 → L2 校验管道，而非仅对原失败项做增量校验
- **输出**: `clarification` 对象，含 `natural_language` 文本、`options[]` 列表、`clarification_type`、`round`（当前轮次）、`max_rounds`（最大轮次）
- **示例反问模板**: 
  - 歧义: "航线 R-3 未在系统中找到。您是否指的是以下航线之一？" + 候选列表
  - 缺失参数: "您指定的任务缺少执行人员。请指定一位飞手。"

#### FR-DECISION-03: 缺失参数决策

- **描述**: 判断输入中是否缺少关键参数，并决策处理方式
- **输入**: `params` 列表 + 各 `ParamValue.required` 标记
- **处理逻辑**:
  1. 检查所有 `required = true` 的参数是否存在
  2. 检查参数是否有 `default_value`:
     - 有默认值 → 填充默认值，置信度降 0.05，流程继续
     - 无默认值 → 标记为缺失参数
  3. 汇总所有缺失参数
- **输出**: 
  - 若无缺失参数 → 无操作
  - 若有缺失且有默认值 → 在 `standardized_params` 中填充默认值
  - 若有缺失且无默认值 → 判决最低降为 CLARIFY（除非已有 HARD_FAIL），在 `clarification` 中列出缺失项

---

## 4. 接口需求

### 4.1 输入接口 (ValidationInput)

#### 4.1.1 结构定义

```
ValidationInput
├─ raw_user_text: str              [必须] 用户原始自然语言输入文本
├─ entities: list[EntityRef]       [必须] NLP 输出的实体引用列表
│   ├─ type: EntityType            [必须] 实体类型枚举
│   ├─ value: str                  [必须] 实体标识值
│   ├─ confidence: float           [必须] 实体识别置信度 [0.0, 1.0]
│   ├─ raw_mention: str            [必须] 用户原文中的实体片段
│   └─ candidates: list[str]       [可选] 消歧候选列表
├─ params: list[ParamValue]        [必须] 参数键值对列表
│   ├─ name: str                   [必须] 参数名
│   ├─ param_type: str             [必须] 参数类型 (numeric/enum/coordinate/datetime/string)
│   ├─ value: any                  [必须] 参数值
│   ├─ confidence: float           [必须] 参数识别置信度 [0.0, 1.0]
│   ├─ raw_span: str               [必须] 参数在原文中的文本片段
│   ├─ unit: str                   [可选] 单位 (m, km, kg, s, min, h)
│   ├─ bounds: [min, max]          [可选] 合法值域范围
│   ├─ required: bool              [可选] 是否必填参数
│   └─ default_value: any          [可选] 缺失时的默认值
├─ session_id: str                 [必须] 会话标识，用于多轮交互和时空冲突检测
├─ timestamp: datetime             [必须] 校验请求时间戳
├─ device_sn: str                  [必须] 发起请求的设备序列号
├─ user_id: str                    [可选] 用户标识
├─ user_role: str                  [可选] 用户角色
├─ conversation_context: dict      [可选] 多轮对话上下文
├─ task_id: str                    [可选] 关联任务 ID
└─ priority: str                   [可选] 任务优先级 (low/normal/high/critical)
```

#### 4.1.2 明确不进入输入的字段

以下字段**不得**出现在 ValidationInput 中，以确保模块无关原则：

- `model_name`, `model_version`, `prompt_template`, `token_count`, `logprobs` — 模型内部信息
- `source_module` — 上游模块标识（校验中间件对所有模块一视同仁）
- `raw_llm_response_text` — 原始完整模型输出（诊断用途可通过独立通道上报，不参与校验决策）

### 4.2 输出接口 (ValidationOutput)

#### 4.2.1 结构定义

```
ValidationOutput
├─ request_id: str                 [always] 请求唯一标识
├─ timestamp_iso8601: str          [always] 校验完成时间 (ISO 8601)
├─ verdict: Verdict                [always] 五级判决
├─ overall_confidence: float       [always] 综合置信度
├─ l0_result: LayerResult          [always] L0 层校验结果
├─ l1_result: LayerResult          [always] L1 层校验结果
├─ l2_result: LayerResult          [always] L2 层校验结果
├─ version_info: VersionInfo       [always] 规则版本 + KB 版本
├─ standardized_params: dict       [PASS/PASSED_WITH_WARNING 时] 标准化后的参数
│   ├─ entities: list[StandardizedEntity]  规范化的实体引用（含 KB ID + WGS84坐标）
│   ├─ params: list[StandardizedParam]     规范化的参数值（含 ISO 8601 时间 + 默认值填充）
│   └─ coordinates: WGS84                 统一坐标格式
├─ clarification: Clarification    [CLARIFY 时] 反问信息
│   ├─ natural_language: str      自然语言反问
│   ├─ options: list[str]         可选项列表
│   └─ clarification_type: str    反问类型
├─ escalation: EscalationInfo      [ESCALATED 时] 升级信息
│   ├─ reason: str                升级原因
│   ├─ failed_rules: list[str]    触发升级的规则 ID 列表
│   └─ evidence: list[str]        规则证据列表
├─ rejection: RejectionInfo        [REJECTED 时] 拒绝信息
│   ├─ reason: str                拒绝原因
│   ├─ layer: str                 触发拒绝的层次 (L0/L1/L2/DECISION)
│   └─ details: list[FailureDetail] 逐条失败详情
├─ entity_validations: list        [调试] 逐实体逐字段校验详情
│   ├─ field_validations: list    逐字段校验结果
│   ├─ accepted_entities: list    通过校验的实体列表
│   ├─ rejected_entities: list    未通过的实体列表
│   └─ hallucination_flags: list  幻觉标记实体列表
└─ audit_trail: list[RuleTrace]    [调试] 逐规则审计轨迹
    ├─ rule_id: str               规则 ID
    ├─ passed: bool               是否通过
    ├─ duration_us: int           耗时 (微秒)
    └─ evidence: str              证据文本
```

#### 4.2.2 Verdict 枚举值

| 值 | 语义 | 下游行为 |
|----|------|----------|
| `PASS` | 全部通过 | 自动下发标准化参数 |
| `PASSED_WITH_WARNING` | 通过但附警告 | 下发参数 + 警告信息 |
| `CLARIFY` | 需用户澄清 | 返回反问问题，暂停执行 |
| `ESCALATED` | 升级人工 | 推送人工审核队列 |
| `REJECTED` | 拒绝 | 阻断，不执行 |

#### 4.2.3 LayerResult 结构

```
LayerResult
├─ status: str                     "PASS" | "SOFT_FAIL" | "HARD_FAIL" | "SHORT_CIRCUIT" | "NOT_EXECUTED"
├─ confidence_penalty: float       本层的置信度扣减值
├─ failures: list[FailureDetail]   本层产生的失败项
│   ├─ field: str                 失败涉及的字段/实体
│   ├─ reason: str                失败原因
│   ├─ mode: str                  HARD_FAIL / SOFT_FAIL
│   └─ detail: str                详细证据
├─ duration_ms: float             本层总耗时
└─ checks_executed: int           本层执行的检查项数量
```

---

## 5. 数据需求

### 5.1 KB 实体模型

知识库包含 9 种核心实体类型，每种实体有独立的数据库表。

#### 5.1.1 实体类型总览

| 序号 | 实体类型 | 表名 | 关键 L1 字段 | 关键 L2 字段 | MVP 种子量 |
|------|----------|------|-------------|-------------|-----------|
| 1 | DEVICE (设备) | `device` | id, name, status | max_range_m, max_payload_kg, bvlos_capable, rtk_capable, firmware_version | 4 |
| 2 | ROUTE (航线) | `route` | id, name, status | total_distance_m, max_altitude_m, waypoints_json, bbox_*, requires_bvlos | 3 |
| 3 | MISSION_ZONE (巡检区域) | `mission_zone` | id, name, status | boundary_json, altitude_max_m, communication_coverage | 3 |
| 4 | AIRPORT (起降点) | `airport` | id, name, status | latitude, longitude, supported_models_json | 3 |
| 5 | PERSONNEL (人员) | `personnel` | id, name, status | certifications_json, device_certifications_json, max_concurrent_drones | 5 |
| 6 | SENSOR (传感器) | `sensor` | id, name, status | compatible_devices_json, resolution, sensor_type | 4 |
| 7 | PAYLOAD (载荷) | `payload` | id, name, status | weight_kg, compatible_devices_json, required_sensor_ids_json | 4 |
| 8 | ALGORITHM (算法) | `algorithm` | id, name, status | required_sensor_types_json, min_resolution, version | 3 |
| 9 | TASK (任务) | `task` | id, name, status | scheduled_start, scheduled_end, device_id, priority | - |

#### 5.1.2 统一实体字段模式

每张实体表必须包含以下公共字段：

| 字段 | 类型 | 用途 |
|------|------|------|
| `id` | TEXT (PK) | 规范标识符，L1 精确匹配主键 |
| `name` | TEXT | 人类可读名称，L1 匹配和模糊搜索基准 |
| `status` | TEXT | 状态枚举，L1 可用性校验核心字段 |
| `description` | TEXT | BGE-M3 嵌入向量计算的源文本 |
| `metadata_json` | TEXT | JSON 格式扩展元数据 |
| `created_at` | TEXT | 记录创建时间 |
| `updated_at` | TEXT | 记录最后更新时间 |

#### 5.1.3 状态枚举

各实体类型的合法状态值：

| 实体类型 | 状态枚举 |
|----------|----------|
| DEVICE | `active` / `maintenance` / `offline` / `retired` |
| ROUTE | `active` / `inactive` / `maintenance` |
| MISSION_ZONE | `active` / `inactive` / `restricted` |
| AIRPORT | `active` / `inactive` / `maintenance` |
| PERSONNEL | `active` / `inactive` / `suspended` |
| SENSOR | `active` / `calibration` / `repair` / `inactive` |
| PAYLOAD | `active` / `maintenance` / `inactive` |
| ALGORITHM | `active` / `deprecated` / `inactive` |
| TASK | `created` / `planned` / `approved` / `executing` / `completed` / `failed` / `cancelled` |

### 5.2 辅助数据结构

#### 5.2.1 entity_aliases (实体别名表)

- **用途**: 为 L1 模糊匹配提供候选别名，加速 Levenshtein 编辑距离计算的候选集预筛选
- **别名类型**: `abbreviation` (缩写), `code` (编码), `legacy` (历史名称), `common` (常用称呼), `pinyin` (拼音)
- **查询模式**: 精确匹配优先 → 前缀/子串筛选 → Python 层编辑距离排序 → top-k 候选

#### 5.2.2 entity_embeddings (实体嵌入向量表)

- **用途**: 存储 BGE-M3 嵌入向量，支持 L1 语义匹配
- **嵌入源文本格式**: `[{entity_type}] {name}: {description}`
- **策略**: 每个实体存储 2 条嵌入记录 (`embedding_version`: v1 / v2)，v2 额外包含别名信息
- **MVP 实现**: 表中存储 JSON 文本形式的向量，服务启动时加载至 FAISS 内存索引 (`IndexFlatIP`)，校验时在内存中检索

#### 5.2.3 entity_relationships (实体关联表)

- **用途**: 表达实体间的部署关联，支持 L1 关系查询和 L2 兼容性校验
- **关系类型**:
  - `carries`: 设备搭载载荷
  - `mounts`: 载荷安装传感器
  - `located_in`: 航线/实体位于区域内
  - `certified_for`: 人员认证操作设备
  - `based_at`: 设备常驻于起降点
  - `depends_on`: 算法依赖传感器
  - `assigned_to`: 任务分配给人员
  - `uses`: 任务使用设备/航线/载荷/算法
- **时效性**: `is_current` 标记当前有效关系，`effective_from` / `effective_until` 控制有效期

#### 5.2.4 rules (L2 约束规则定义表)

- **用途**: 存储 L2 所有规则的定义、分类、触发条件和判定逻辑
- **核心字段**: `rule_id`, `name`, `category`, `failure_mode`, `severity`, `involved_entity_types_json`, `condition_template`, `evidence_template`

#### 5.2.5 audit_log (审计日志表)

- **用途**: 每次校验完成后写入完整记录，支持事后复盘和规则调优
- **核心字段**: `request_id`, `verdict`, `overall_confidence`, `l0/l1/l2_result_json`, `rule_traces_json`, `total_duration_ms`, `kb_version`, `raw_input_json`, `prev_record_hash`
- **链式防篡改**: 每条审计记录的 `prev_record_hash` 字段存储上一条记录的 SHA-256 哈希值。计算方式: `SHA-256(上一条记录的完整 JSON 序列化文本)`。首条记录（无前驱）的 `prev_record_hash` 置为全零哈希（64 个 '0'）。此机制确保审计日志的完整性——任何对历史记录的篡改都会导致后续记录的哈希链断裂。（静态加密延后至 V2 实现）
- **保留策略**: MVP 阶段全量保留；完整版 90 天热数据 + 归档至对象存储

#### 5.2.6 flight_plans (飞行计划注册表)

- **用途**: 多机空域冲突检测的核心数据源
- **关键查询**: 同一设备时间窗口重叠检测；同一空域多设备并发检测
- **并发控制**: `version` 列支持乐观锁

#### 5.2.7 no_fly_zones (禁飞区表)

- **用途**: L2 空间约束校验的数据源
- **区域类型**: `permanent` (永久), `temporary` (临时 NOTAM), `restricted` (限制飞区), `danger` (危险区), `warning` (警告区)
- **空间索引**: MVP 用 bbox 预筛选 + shapely 精确检测；完整版用 PostGIS GiST

#### 5.2.8 firmware_compatibility (固件兼容性矩阵)

- **用途**: L2 固件兼容性校验数据源
- **查询模式**: 按 `device_model` + `firmware_min`/`firmware_max` 检索兼容的载荷、算法、传感器

### 5.3 嵌入向量存储

#### MVP 阶段

- **存储**: SQLite `entity_embeddings.embedding_json` (TEXT 列，JSON 浮点数组)
- **运行时**: 服务启动时全量加载至 FAISS `IndexFlatIP` 内存索引
- **维度**: 1024 (BGE-M3)
- **检索方式**: 内积相似度 (Inner Product)
- **加载策略**: 按 `entity_type` 加载，支持按类型构建独立索引

#### 完整版阶段

- **存储**: PostgreSQL `VECTOR(1024)` 列
- **索引**: pgvector HNSW (分层可导航小世界图)
- **检索方式**: 近似最近邻 (ANN)，查数据库

---

## 6. 非功能需求

### 6.1 性能需求

#### 6.1.1 端到端延迟

| 指标 | 目标值 | 测量条件 |
|------|--------|----------|
| P50 延迟 | <= 150ms | 典型输入 (3-5 实体, 5-8 参数, 冷启动除外) |
| P95 延迟 | <= 300ms | 典型输入，含最坏情况语义兜底搜索 |
| P99 延迟 | <= 500ms | 含 FAISS 索引重建后的首次请求 |

#### 6.1.2 各层延迟预算

| 层次 | 预算 | 说明 |
|------|------|------|
| L0 (形态校验) | < 5ms | 纯形式逻辑，不进外部系统 |
| L1 (事实校验) | < 30ms | 含 KB 查询 + 可能的语义搜索 |
| L2 (约束校验) | < 200ms | 含空间计算 (shapely) |
| 路由决策 | < 5ms | 置信度计算 + 判决映射 |
| 序列化/反序列化 | < 60ms | 输入反序列化 + 输出序列化 |

#### 6.1.3 吞吐量

| 指标 | 目标值 |
|------|--------|
| 并发请求 | MVP: 10 QPS; 完整版: 100 QPS |
| KB 查询 QPS | >= 1000 (单表主键查询) |
| 语义搜索 QPS | >= 500 (FAISS 单索引) |

#### 6.1.4 端到端硬超时

每次校验请求设置端到端硬超时，确保系统在异常情况下不会无限等待。

| 参数 | 值 | 说明 |
|------|-----|------|
| 硬超时时间 | 3000 ms（可配置） | 从请求进入校验管道开始计时 |
| 超时行为 | 中断所有仍在执行的校验步骤 | L0/L1/L2 中未完成的层标记为 `TIMEOUT` |
| 超时判决 | 降级为 CLARIFY | 已完成的层结果保留，未完成层的 confidence_penalty 按该层最大扣分处理 |
| 配置项 | `validation.hard_timeout_ms` | 可在部署配置中按环境调整 |

### 6.2 安全与隐私需求

#### 6.2.1 数据不外传硬约束

- **规则**: `raw_user_text` 及所有调度指令相关数据**绝对不得**发送至任何外部 API
- **覆盖范围**: 包含但不限于 OpenAI API、第三方 NLP 服务、云端日志服务、外部监控系统
- **实现约束**: 
  - 嵌入模型 (BGE-M3) 必须本地部署，在进程内或独立 GPU 服务上运行
  - 日志系统不得将 `raw_user_text` 写入外部存储
  - 所有 KB 数据存储在本地数据库

#### 6.2.2 注入防护

- **L0 注入检测**: 必须扫描所有文本字段中的已知注入模式
- **输出脱敏**: 审计日志中存储的 `raw_input_json` 可按需脱敏 `raw_user_text`
- **最小权限**: 校验中间件运行时仅需 KB 读权限和审计日志写权限

### 6.3 可靠性需求

#### 6.3.1 降级策略

| 场景 | 策略 |
|------|------|
| KB 不可用 (DB 连接失败) | fail-closed: 所有请求 REJECTED，返回 "KB_UNAVAILABLE" 错误码 |
| 嵌入模型不可用 | 降级: 语义匹配跳过，模糊匹配作为 L1 最终兜底，置信度额外 -0.10 |
| L2 规则引擎异常 | fail-open: 单条规则超时/异常 → 该规则标记为 UNKNOWN，不阻断整体流程，置信度 -0.05 |
| 审计日志写入失败 | 降级: 校验流程不受影响，错误记录到本地 stderr，不重试 |

#### 6.3.2 Fail-Closed vs Fail-Open

| 层次 | 策略 | 原因 |
|------|------|------|
| L0 | Fail-Closed | 形态未知的输入不可安全处理 |
| L1 实体存在性 | Fail-Closed | 关键实体不存在意味着调度无意义 |
| L1 语义搜索降级 | Fail-Open (置信度惩罚) | 语义搜索是增强能力，非核心路径 |
| L2 规则 | Fail-Open (单规则级别) | 单条规则失败不应阻断整个校验 |
| 整体判决 | Fail-Closed | 安全性优先：不确定 → 拒绝/升级 |

#### 6.3.3 数据一致性

- **KB 版本绑定**: 每次校验输出携带 `kb_version` 和 `rule_set_version`，确保审计日志可复现校验环境
- **TOCTOU 防护**: 在 L1 实体查询和 L2 规则评估之间，检测 KB 版本是否变化。若变化 → 标记 `toctou_guard_passed = 0`，但不改变判决（仅记录）
- **飞行计划乐观锁**: `flight_plans.version` 列防止并发注册冲突

### 6.4 可审计性需求

- **全量审计日志**: 每次校验必须写入 `audit_log` 表，包含完整输入快照、各层结果、逐规则轨迹和性能数据
- **逐规则耗时**: `audit_trail` 中每条 `RuleTrace` 必须记录 `duration_us` (微秒级)
- **可复现性**: `version_info` 中的版本号允许事后用相同 KB 版本和规则集重放校验
- **审计查询**: 支持按时间范围、判决类型、请求 ID 查询历史校验记录
- **安全事件标记**: 注入检测触发时，审计日志中需记录安全标记

### 6.5 可扩展性需求

#### 6.5.1 MVP → 完整版迁移路径

| 维度 | MVP | 完整版 | 迁移方式 |
|------|-----|--------|----------|
| 数据库 | SQLite | PostgreSQL + PostGIS + pgvector | DDL 迁移脚本 + 数据导出导入 |
| 集成方式 | Python 函数调用 (同进程) | HTTP/gRPC 独立服务 | 用 Adapter 模式封装，调用方无感知 |
| 规则引擎 | Python 原生函数 + 装饰器注册 | JSONLogic 解释器 | 规则从 Python 函数迁移为 JSONLogic 表达式，元数据不变 |
| 嵌入模型 | BGE-M3 进程内加载 | BGE-M3 独立 GPU 服务 | 从 FAISS 内存索引迁移到 pgvector HNSW |
| 空间查询 | Python shapely + bbox | PostGIS `ST_Intersects` | SQL 改造，接口不变 |
| 模糊匹配 | Python Levenshtein + aliases | PostgreSQL `pg_trgm` GIN 索引 | SQL 改造，接口不变 |
| 规则数量 | 3 条 | 18 条 | 逐步在 `rules` 表中注册新规则 |
| 实体数量 | 每种 3-5 条种子数据 | 每种 100-300 条 | KB 批量导入工具 |

#### 6.5.2 新实体类型接入

- 新增实体类型需: (1) 创建实体表 (遵循统一字段模式), (2) 注册别名, (3) 生成嵌入向量, (4) 定义关联关系, (5) 添加 L2 规则
- 校验管道 (L0/L1/L2) 对实体类型是泛型的，新实体类型接入不修改校验引擎代码

#### 6.5.3 新规则接入

- 通过 `rules` 表注册新规则，定义触发实体类型、判定逻辑和失败模式
- 规则引擎根据 `involved_entity_types_json` 自动筛选和执行，添加规则不修改引擎代码

---

## 7. 验收标准

### 7.1 MVP 验收条件

#### 7.1.1 功能完整性

| 编号 | 验收项 | 验收标准 |
|------|--------|----------|
| AC-01 | L0 形态校验 | JSON 非法输入被 REJECTED (短路)；Schema 违规输入被 REJECTED 并列出所有违规字段；注入文本被检测并 REJECTED |
| AC-02 | L1 实体存在性校验 | 精确匹配命中率 >= 95%（已知实体输入）；模糊匹配候选列表 top-3 包含正确实体概率 >= 80%；语义匹配（BGE-M3）在已知实体变体中召回率 >= 85% |
| AC-03 | L1 实体可用性校验 | 状态为 `active` 的实体 PASS；非 `active` 的关键实体触发 HARD_FAIL |
| AC-04 | L1 值域校验 | 越界数值参数被准确检测；WGS84 坐标合法性校验正确 |
| AC-05 | L1 虚假实体检测 | 用户原文中未出现的实体被标记为疑似幻觉；高度可疑幻觉 + 弱匹配的关键实体触发 REJECTED |
| AC-06 | L2 MVP 3 条规则 | 航程+RTH 裕度、载荷重量、禁飞区三条规则在给定正例/反例输入下判断正确率 100% |
| AC-07 | 路由决策 | 五级判决按置信度区间正确映射；HARD_FAIL 正确覆盖默认判决 |
| AC-08 | CLARIFY 反问 | 模糊匹配场景生成带候选列表的反问；缺失参数场景生成带缺失项列表的反问 |
| AC-08a | CLARIFY 轮次限制 | 同一 session 内 CLARIFY 轮次不超过 3 轮；第 4 次触发 CLARIFY 时自动升级为 ESCALATED |
| AC-08b | CLARIFY 超时处理 | 反问发出后 60 秒无用户回应 → 自动升级为 ESCALATED，escalation.reason 包含 "CLARIFY_TIMEOUT" |
| AC-08c | CLARIFY 重入管道 | 用户回应 CLARIFY 后，系统重新执行完整 L0 → L1 → L2 校验管道，而非仅增量校验原失败项 |
| AC-09 | 输出完整性 | ValidationOutput 所有必填字段均填充；PASS/WARNING 时 `standardized_params` 非空；CLARIFY/ESCALATED/REJECTED 时对应字段非空 |
| AC-10 | 审计日志 | 每次校验写入 `audit_log`；包含各层耗时和逐规则轨迹 |

#### 7.1.2 性能验收

| 编号 | 验收项 | 验收标准 |
|------|--------|----------|
| AC-P01 | P95 端到端延迟 | <= 300ms (典型输入: 4 实体, 6 参数) |
| AC-P02 | L0 延迟 | <= 5ms |
| AC-P03 | L1 延迟 (不含语义搜索) | <= 15ms |
| AC-P04 | L2 延迟 (3 条规则) | <= 50ms |
| AC-P05 | 冷启动时间 | <= 30s (含 FAISS 索引加载 + BGE-M3 模型加载) |
| AC-P06 | 内存占用 | <= 4GB (含 BGE-M3 模型 + FAISS 索引) |

#### 7.1.3 质量验收

| 编号 | 验收项 | 验收标准 |
|------|--------|----------|
| AC-Q01 | 误拒率 (False Reject) | < 5% (对合法的、已知实体+合法规约的输入不应 REJECTED) |
| AC-Q02 | 漏检率 (False Accept) | 0 (对包含不存在的关键实体、值域越界、禁飞区冲突的输入，不得 PASS) |
| AC-Q03 | 测试覆盖 | 16 个回归测试用例 (对应 need.txt 中的 16 个校验场景) 全部通过 |
| AC-Q04 | 数据不外传合规 | 所有外部 API 调用审计通过；BGE-M3 确认为本地部署 |

### 7.2 完整版验收条件

#### 7.2.1 功能扩展

| 编号 | 验收项 | 验收标准 |
|------|--------|----------|
| AC-F01 | 18 条 L2 规则全量 | 所有 18 条规则在给定正例/反例输入下判断正确率 >= 99% |
| AC-F02 | HARD_FAIL vs SOFT_FAIL | 规则失败模式分类合理性验证：安全关键规则全部为 HARD_FAIL，无降级为 SOFT_FAIL 的安全关键规则 |
| AC-F03 | 并发校验 | 10 并发请求无数据竞争、无状态污染 |
| AC-F04 | 规则版本回滚 | 支持将规则集版本回滚至上一版本，回滚后审计日志记录正确的 `rule_set_version` |

#### 7.2.2 性能提升

| 编号 | 验收项 | 验收标准 |
|------|--------|----------|
| AC-PF01 | P95 端到端延迟 | <= 200ms (PostGIS + pgvector HNSW 优化后) |
| AC-PF02 | 吞吐量 | 100 QPS 持续 5 分钟无降级 |
| AC-PF03 | KB 查询延迟 | 模糊匹配 p95 < 10ms (pg_trgm GIN)；语义搜索 p95 < 15ms (pgvector HNSW) |
| AC-PF04 | 空间查询延迟 | 禁飞区/区域范围检测 p95 < 20ms (PostGIS GiST) |

#### 7.2.3 运维能力

| 编号 | 验收项 | 验收标准 |
|------|--------|----------|
| AC-O01 | 审计日志轮转 | 90 天热数据 + 自动归档到对象存储 |
| AC-O02 | 健康检查端点 | HTTP 200 当 KB 可连接 + 规则引擎可用 + 嵌入服务可达 |
| AC-O03 | 指标暴露 | Prometheus 格式: 请求数、判决分布、各层 p50/p95/p99 延迟、规则命中率 |
| AC-O04 | KB 在线更新 | 支持不停机更新实体数据和规则版本，校验切换为新版本 |

---

**文档结束**

---

## V2.1 修订记录

**修订日期**: 2026-07-24  
**修订范围**: MVP 安全加固——仅修复 MVP 阶段不修则无法安全运行的问题，其余标注延后

### 本次修改内容

| 编号 | 修改项 | 修改位置 | 修改内容 |
|------|--------|----------|----------|
| TO-01 | 端到端硬超时 | 6.1.4（新增） | 增加每次校验请求端到端硬超时 3000ms（可配置），超时后中断未完成层并标记 TIMEOUT，判决降级为 CLARIFY |
| EDGE-01 | 输入规模限制 | FR-L0-02 第 8 项（新增） | raw_user_text 最大 4096 字符、entities 最多 20 个、params 最多 30 个，超出则 REJECTED |
| B1-B3 | CLARIFY 反问闭环 | FR-DECISION-02、AC-08a/b/c（新增） | 最大 CLARIFY 轮次 = 3；60 秒超时自动 ESCALATED；用户回应后重入完整 L0→L1→L2 管道；新增 3 条验收标准 |
| 6.1 | 模糊阈值量化 | FR-L0-03、FR-L1-03、FR-L1-04 | "大量重复 tokens" → "同一 token 连续重复 >= 50 次"；"超长字符串" → "单个字符串字段 > 10,000 字符"；"非超远未来" → "超过当前时间 365 天"；"一定容差" → 编辑距离容差公式（长度 <= 50 时 <= 3，否则 <= 5%，含空白标准化预处理） |
| AUDIT-01 | 审计日志链式防篡改 | 5.2.5 audit_log | 新增 `prev_record_hash` 字段，每条记录包含上一条记录的 SHA-256 哈希，形成链式防篡改结构。静态加密延后至 V2 |

### 延后至 V2 处理

以下问题经评估不作为 MVP 阻塞项，延后至 V2 版本处理：

| 编号 | 延后项 | 原因 |
|------|--------|------|
| DEFER-01 | 置信度公式从 1.0 起始的问题 | 改动影响面大（涉及所有 SOFT_FAIL 扣分权重重新标定和回归测试），MVP 先接受当前公式，V2 重构置信度模型 |
| DEFER-02 | 完整错误码枚举目录 | MVP 以字符串 reason 描述错误即可满足审计和调试需求，V2 统一编码 |
| DEFER-03 | L2 规则引擎整体崩溃降级 | 当前 6.3.1 已有单规则级 fail-open 策略，整体崩溃场景触发 6.1.4 硬超时即可兜底 |
| DEFER-04 | TOCTOU 自动干预 | 当前 6.3.3 已做检测+记录（不改变判决），自动干预策略（如自动重试）需 V2 设计 |
| DEFER-05 | 速率限制和熔断器 | MVP 10 QPS 并发目标下，由上游网关统一管控即可，V2 独立服务化后内置 |
| DEFER-06 | CLARIFY 响应二次注入检测 | L0-03 注入检测在重入管道时对合并后的输入统一执行，可覆盖 CLARIFY 响应的注入风险 |
| DEFER-07 | Phase 1/2 规则的完整规格 | MVP 仅需 3 条核心规则（H-PHY-001, H-PHY-003, H-SPA-001），Phase 1/2 共 15 条已在 3.3.2/3.3.3 列出要点，完整判定逻辑在 V2 补充 |
| DEFER-08 | 多设备空域冲突检测 | 当前 flight_plans 表已建，FR-L2-007 已覆盖同设备时间冲突，多设备空域冲突需 V2 增加空间交叉分析逻辑 |
| DEFER-09 | raw_user_text 强制脱敏 | 当前 6.2.2 标注为"可按需脱敏"，V2 根据合规要求决定是否改为强制脱敏并明确脱敏算法 |
