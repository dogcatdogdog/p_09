# LLM 输出校验中间件 — MVP V1 开发计划

**版本**: V1.0  
**日期**: 2026-07-24  
**工期**: 3-4 周（双人并行）/ 5-6 周（单人串行）

---

## 1. MVP 范围定义

### 1.1 本阶段交付

| 模块 | 内容 |
|------|------|
| L0 形态校验 | JSON 合法性 + Schema 合规 + 基础注入检测（3 种模式） |
| L1 事实校验 | 实体精确匹配 + 别名匹配 + Levenshtein 模糊匹配 + 实体可用性 + 值域越界 + 虚假实体检测 |
| L2 约束校验 | 3 条核心规则：航程+RTH 裕度(H-PHY-001)、载荷重量(H-PHY-003)、禁飞区(H-SPA-001) |
| 路由决策 | 五级判决 + 置信度计算 + 基础 CLARIFY 反问生成（单次，不含轮次/超时管理） |
| KB | SQLite（19 张表）+ 种子数据（4 设备 + 3 航线 + 50+ 条） |
| 审计日志 | 基础写入（hash 链占位，V2 启用） |
| CLI 入口 | `python -m validation <input.json>` |
| 测试 | 单元测试 + 16 个回归用例 + 性能基准 |

### 1.2 明确不做（延后记录见附录 A）

- BGE-M3 语义向量匹配
- CLARIFY 反问轮次限制和超时管理
- 审计日志 SHA-256 链式防篡改
- TOCTOU 校验-下发间竞态检测
- 注入检测高级模式（homoglyph、Unicode 混淆）
- 独立 HTTP/gRPC 服务
- PostgreSQL/PostGIS/pgvector 迁移
- Phase 1/2 的 15 条 L2 规则
- 规则热更新
- 速率限制和熔断器

---

## 2. 项目目录结构（目标状态）

```
validation-middleware/
├── pyproject.toml
├── requirements.txt
├── README.md
├── src/
│   └── validation/
│       ├── __init__.py              # 公开 API: validate()
│       ├── orchestrator.py          # 端到端编排器
│       ├── config.py                # 配置管理 (YAML + env)
│       ├── logging_config.py        # 结构化日志
│       ├── models/
│       │   ├── __init__.py
│       │   ├── enums.py             # EntityType, Verdict, FailureMode 等
│       │   ├── input.py             # ValidationInput, EntityRef, ParamValue
│       │   └── output.py            # ValidationOutput, LayerResult, Clarification 等
│       ├── l0/
│       │   ├── __init__.py
│       │   ├── orchestrator.py      # L0 编排器 (串行，短路)
│       │   ├── json_validator.py    # FR-L0-01
│       │   ├── schema_validator.py  # FR-L0-02 (含输入规模限制)
│       │   └── injection_detector.py # FR-L0-03 (基础版)
│       ├── l1/
│       │   ├── __init__.py
│       │   ├── orchestrator.py      # L1 编排器 (按实体并行)
│       │   ├── entity_existence.py  # FR-L1-01: 精确+别名+模糊匹配
│       │   ├── entity_availability.py # FR-L1-02
│       │   ├── value_range.py       # FR-L1-03
│       │   ├── hallucination_detector.py # FR-L1-04
│       │   └── fuzzy_match.py       # Levenshtein 编辑距离
│       ├── l2/
│       │   ├── __init__.py
│       │   ├── orchestrator.py      # L2 编排器 (按规则并行)
│       │   ├── rule_engine.py       # 规则引擎框架 + @register_rule
│       │   ├── expression_eval.py   # 安全表达式求值器 (AST 白名单)
│       │   └── rules/
│       │       ├── __init__.py
│       │       ├── range_rth.py     # H-PHY-001
│       │       ├── payload_weight.py # H-PHY-003
│       │       └── no_fly_zone.py   # H-SPA-001
│       ├── decision/
│       │   ├── __init__.py
│       │   ├── router.py            # 路由决策 + 置信度计算
│       │   ├── output_builder.py    # ValidationOutput 构建
│       │   └── clarify.py           # CLARIFY 反问生成 (单次)
│       ├── audit/
│       │   ├── __init__.py
│       │   └── logger.py            # 审计日志写入
│       └── kb/
│           ├── __init__.py
│           ├── connection.py        # SQLite 连接管理
│           ├── schema.py            # DDL 执行
│           ├── seed.py              # 种子数据加载
│           └── repository.py        # EntityRepo, AliasRepo, RulesRepo, AuditRepo
├── tests/
│   ├── conftest.py                  # 全局 fixtures (内存 SQLite, 样本输入)
│   ├── fixtures/
│   │   ├── validation_inputs/       # 16+ 个 JSON 测试用例
│   │   └── expected_outputs/        # 预期输出 JSON（一一对应）
│   ├── unit/
│   │   ├── test_l0_json.py
│   │   ├── test_l0_schema.py
│   │   ├── test_l0_injection.py
│   │   ├── test_l1_existence.py
│   │   ├── test_l1_fuzzy.py
│   │   ├── test_l1_availability.py
│   │   ├── test_l1_value_range.py
│   │   ├── test_l1_hallucination.py
│   │   ├── test_l2_engine.py
│   │   ├── test_l2_range_rth.py
│   │   ├── test_l2_payload.py
│   │   ├── test_l2_nofly.py
│   │   ├── test_decision_router.py
│   │   ├── test_clarify.py
│   │   ├── test_audit.py
│   │   └── test_repository.py
│   ├── integration/
│   │   └── test_pipeline.py         # 端到端管道
│   ├── regression/
│   │   └── test_regression.py       # 16 个回归用例
│   └── performance/
│       └── test_benchmark.py
└── docs/
    ├── 需求文档-LLM输出校验中间件.md
    ├── 开发计划-MVP-V1.md            # 本文件
    ├── kb-database-schema.sql
    └── reference/
        ├── 00-项目范围与设计决策.md
        ├── 01-失败模式分层.md
        ├── 02-输入输出契约.md
        ├── 03-架构设计.md
        ├── 04-KB数据库Schema.md
        └── 05-L2规则规格.md
```

---

## 3. Phase 划分与任务清单

### Phase 0: 项目基础设施 (3-4 人天)

**里程碑 M0**: `import validation` 无报错，SQLite KB 可查询，种子数据就绪

#### T-0.1 项目脚手架搭建 (0.5 天)
- **交付物**: `pyproject.toml`, `requirements.txt`, 目录结构, `README.md`
- **依赖**: 无
- **验证**: `pip install -e .` 成功

#### T-0.2 数据模型定义 (1.5 天)
- **交付物**: `models/enums.py`, `models/input.py`, `models/output.py`
- **依赖**: 无，可与 T-0.1 并行
- **验证**: Pydantic model_validate() 正常/异常输入正确
- **参考**: SRS 4.1/4.2, `src/validation_output.py`

#### T-0.3 配置管理 + 日志系统 (1 天)
- **交付物**: `config.py`, `logging_config.py`
- **依赖**: T-0.1
- **验证**: YAML 配置加载、环境变量覆盖、结构化日志输出
- **关键配置项**: 硬超时 3000ms、模糊匹配阈值、RTH 默认裕度 25%、CLARIFY 超时 60s

#### T-0.4 KB 数据库初始化 + 种子数据 (1.5 天)
- **交付物**: `kb/schema.py`, `kb/seed.py`, `kb/connection.py`
- **依赖**: 无，可与 T-0.2/T-0.3 并行
- **验证**: 19 张表创建成功，种子数据 INSERT 成功，FK 引用完整

#### T-0.5 KB 访问层 (Repository) (1 天)
- **交付物**: `kb/repository.py`
- **依赖**: T-0.4
- **验证**: 每个 Repo 方法有单元测试
- **核心方法**: entity_exact_match, entity_by_id, get_aliases_by_type, get_active_rules, get_active_no_fly_zones, insert_audit_log

---

### Phase 1: L0 形态校验 + L1 事实校验 (6-8 人天)

**里程碑 M1**: 形态和事实两层校验全部通过，16 个 mock case 覆盖

#### T-1.1 L0 JSON 合法性校验 (0.5 天)
- **交付物**: `l0/json_validator.py`
- **依赖**: T-0.2
- **验证**: 合法 JSON 通过；截断 JSON 检测；markdown 代码块剥离
- **并行**: 可与 T-1.2/T-1.3 并行

#### T-1.2 L0 Schema 合规校验 (1 天)
- **交付物**: `l0/schema_validator.py`
- **依赖**: T-0.2
- **验证**: 必填字段缺失、类型错误、枚举非法、输入规模超限、重复字段
- **并行**: 可与 T-1.1/T-1.3 并行

#### T-1.3 L0 注入检测（基础版）(0.5 天)
- **交付物**: `l0/injection_detector.py`
- **依赖**: 无（纯字符串匹配）
- **验证**: 指令覆盖检测、分隔符注入、token 重复 >= 50 次、单字段 > 10000 字符
- **并行**: 可与 T-1.1/T-1.2 并行

#### T-1.4 L0 编排器 (0.5 天)
- **交付物**: `l0/orchestrator.py`
- **依赖**: T-1.1, T-1.2, T-1.3
- **验证**: 串行执行，SHORT_CIRCUIT 正确

#### T-1.5 L1 实体存在性校验（精确+别名）(1.5 天)
- **交付物**: `l1/entity_existence.py`
- **依赖**: T-0.5
- **验证**: 精确 ID 命中、别名命中、NOT_FOUND 标记、candidates 候选列表处理
- **并行**: 可与 T-1.6 部分并行（先完成精确匹配部分）

#### T-1.6 L1 模糊匹配 (Levenshtein) (1 天)
- **交付物**: `l1/fuzzy_match.py`
- **依赖**: T-0.5
- **验证**: 编辑距离排序、top-3 候选、阈值过滤、容差公式正确
- **并行**: 可与 T-1.7/T-1.8 并行

#### T-1.7 L1 实体可用性校验 (0.5 天)
- **交付物**: `l1/entity_availability.py`
- **依赖**: T-1.5
- **验证**: active 通过、maintenance HARD_FAIL、calibration SOFT_FAIL
- **并行**: 可与 T-1.6/T-1.8 并行

#### T-1.8 L1 值域校验 (0.5 天)
- **交付物**: `l1/value_range.py`
- **依赖**: T-0.2
- **验证**: 数值越界、坐标非法、时间格式错误、超 365 天标记
- **并行**: 可与 T-1.6/T-1.7 并行

#### T-1.9 L1 虚假实体检测 (1 天)
- **交付物**: `l1/hallucination_detector.py`
- **依赖**: T-0.2
- **验证**: raw_mention 不在原文中标记、编辑距离容差、关键实体高度可疑→HARD_FAIL
- **并行**: 可与 T-1.6/T-1.7/T-1.8 并行

#### T-1.10 L1 编排器 (1 天)
- **交付物**: `l1/orchestrator.py`
- **依赖**: T-1.5, T-1.6, T-1.7, T-1.8, T-1.9
- **验证**: 三级级联（精确→模糊）、按实体并行、HARD_FAIL 短路、SOFT_FAIL 降置信度

---

### Phase 2: L2 约束校验 + 路由决策 (6-8 人天)

**里程碑 M2**: 端到端管道打通，mock 数据全链路验证

#### T-2.1 安全表达式求值器 (1.5 天)
- **交付物**: `l2/expression_eval.py`
- **依赖**: 无
- **验证**: AST 白名单解析（成员访问/算术/比较/逻辑）；危险操作拒绝；自定义函数 ALL/ANY/NOT 可用
- **重要**: 不使用 Python eval()，实现 AST NodeVisitor 白名单

#### T-2.2 规则引擎框架 (1.5 天)
- **交付物**: `l2/rule_engine.py`（含 @register_rule 装饰器）
- **依赖**: T-0.5, T-2.1
- **验证**: 装饰器注册、按 entity_types 筛选、按 priority 排序、超时捕获 SKIPPED、汇总 RuleTrace

#### T-2.3 规则 H-PHY-001: 航程+RTH 裕度 (0.5 天)
- **交付物**: `l2/rules/range_rth.py`
- **依赖**: T-2.2
- **验证**: 航程充足→PASS；航程不足→HARD_FAIL；恰好相等→PASS
- **并行**: 可与 T-2.4/T-2.5 并行

#### T-2.4 规则 H-PHY-003: 载荷重量 (0.5 天)
- **交付物**: `l2/rules/payload_weight.py`
- **依赖**: T-2.2
- **验证**: 单载荷合规→PASS；多载荷合计超限→HARD_FAIL
- **并行**: 可与 T-2.3/T-2.5 并行

#### T-2.5 规则 H-SPA-001: 禁飞区 (1.5 天)
- **交付物**: `l2/rules/no_fly_zone.py`
- **依赖**: T-2.2
- **验证**: bbox 预筛选正确；shapely 点-多边形相交检测正确；多航点/多禁飞区
- **并行**: 可与 T-2.3/T-2.4 并行

#### T-2.6 L2 编排器 (0.5 天)
- **交付物**: `l2/orchestrator.py`
- **依赖**: T-2.2, T-2.3, T-2.4, T-2.5
- **验证**: 规则并行执行、HARD_FAIL→判决升级为 ESCALATED、耗时记录

#### T-2.7 路由决策引擎 (1.5 天)
- **交付物**: `decision/router.py`
- **依赖**: T-1.10, T-2.6
- **验证**: 五级置信度区间映射正确、HARD_FAIL 覆盖规则、fail-closed 原则

#### T-2.8 ValidationOutput 构建器 + CLARIFY 反问 (1 天)
- **交付物**: `decision/output_builder.py`, `decision/clarify.py`
- **依赖**: T-2.7
- **验证**: 各 verdict 分支字段完整、CLARIFY 反问文本含候选列表

#### T-2.9 审计日志写入 (0.5 天)
- **交付物**: `audit/logger.py`
- **依赖**: T-0.5, T-2.8
- **验证**: 每次校验写入一条记录、prev_record_hash 占位（64 个 '0'）、规则耗时记录正确

---

### Phase 3: 集成验收 (4-5 人天)

**里程碑 M3**: 16 个回归用例通过，P95 < 300ms 达标，验收报告完成

#### T-3.1 端到端编排器 (1 天)
- **交付物**: `orchestrator.py`（主入口 `validate(input) -> output`）
- **依赖**: T-1.4, T-1.10, T-2.6, T-2.7, T-2.8, T-2.9
- **验证**: 全流程通过、3000ms 硬超时、各层短路正确

#### T-3.2 Mock 数据生成 (1 天)
- **交付物**: `tests/fixtures/validation_inputs/`（16+ JSON）+ `tests/fixtures/expected_outputs/`
- **依赖**: T-0.4
- **验证**: 每种 mock case 可独立加载, conftest.py fixture 可复用
- **覆盖场景**: 全通过/带警告/歧义澄清/约束违反/JSON非法/Schema违规/注入/实体不存在/实体不可用/值域越界/虚假实体/航程不足/载荷超重/禁飞区冲突/边界值/多实体并行

#### T-3.3 回归测试 (1.5 天)
- **交付物**: `tests/regression/test_regression.py`（16 个用例）
- **依赖**: T-3.1, T-3.2
- **验证**: 全部 16 个用例通过；误拒率 < 5%；漏检率 0

#### T-3.4 性能基准测试 (0.5 天)
- **交付物**: `tests/performance/test_benchmark.py`
- **依赖**: T-3.1
- **验证**: P95 < 300ms；L0 < 5ms；L1 < 30ms；L2 < 50ms

#### T-3.5 CLI 入口 + README (0.5 天)
- **交付物**: `__init__.py`（公开 API）、`__main__.py`（CLI）、`README.md`（使用说明）
- **依赖**: T-3.1
- **验证**: `python -m validation tests/fixtures/validation_inputs/normal_pass.json` 正常输出

#### T-3.6 验收报告 (0.5 天)
- **交付物**: 对照 SRS 7.1 的验收清单，逐项勾选
- **依赖**: T-3.3, T-3.4

---

## 4. 关键路径

```
T-0.4(KB初始化) → T-0.5(KB访问层) → T-1.5(实体存在性) → T-1.10(L1编排器)
    → T-2.7(路由决策) → T-2.8(输出构建器) → T-3.1(端到端编排器)
    → T-3.3(回归测试) → T-3.6(验收报告)
```

**关键路径长度: ~9 人天**（串行部分）

**可并行任务**:
- Phase 0: T-0.2 (数据模型) 与 T-0.4 (KB) 并行
- Phase 1: T-1.1/T-1.2/T-1.3 (L0 三个校验器) 相互并行；T-1.6/T-1.7/T-1.8/T-1.9 并行
- Phase 2: T-2.3/T-2.4/T-2.5 (三条 L2 规则) 在 T-2.2 完成后并行
- Phase 3: T-3.2 (Mock 数据) 可在 Phase 1/2 空闲期提前准备

---

## 5. 工时汇总

| Phase | 任务数 | 人天 |
|-------|--------|------|
| Phase 0: 基础设施 | 5 | 5.5 |
| Phase 1: L0+L1 | 10 | 8.0 |
| Phase 2: L2+路由 | 9 | 8.5 |
| Phase 3: 集成验收 | 6 | 5.0 |
| **合计** | **30** | **27.0** |

双人并行预估: **3-4 周**（关键路径 9 天 + 缓冲）

---

## 6. Mock 数据策略

### 6.1 数据组织

```
tests/fixtures/
├── validation_inputs/          # 16+ 个 JSON 文件
│   ├── pass_normal.json        # 全通过
│   ├── pass_warning.json       # 带警告通过
│   ├── clarify_ambiguous.json  # 歧义→CLARIFY
│   ├── escalated_constraint.json # L2约束违反→ESCALATED
│   ├── rejected_bad_json.json  # JSON非法→REJECTED
│   ├── rejected_missing_field.json
│   ├── rejected_injection.json
│   ├── rejected_entity_notfound.json
│   ├── rejected_entity_unavail.json
│   ├── rejected_value_range.json
│   ├── rejected_hallucination.json
│   ├── rejected_range_rth.json
│   ├── rejected_payload_weight.json
│   ├── rejected_nofly_zone.json
│   ├── edge_boundary_values.json
│   └── edge_multi_entity.json
└── expected_outputs/           # 一一对应的预期输出
```

### 6.2 关键策略

- **KB 查询**: 使用真实 SQLite 内存数据库（`:memory:`），pytest fixture 每次测试前重建 schema + seed
- **单元测试**: 每个校验器独立测试，mock 依赖的 repo 方法返回值
- **集成测试**: 真实 SQLite + 真实完整管道
- **性能测试**: 真实 SQLite + 典型输入（4 实体 + 6 参数）

---

## 附录 A: 延后功能记录

以下功能经评审确认不作为 MVP 阻塞项，记录于此供后续迭代参考。

| 编号 | 延后功能 | 延后至 | 原因 |
|------|---------|--------|------|
| D-01 | BGE-M3 语义向量匹配 | Phase 1 (V1.1) | 最大单一风险项(5-7天)，精确+模糊匹配已覆盖 80%+ 实体识别场景 |
| D-02 | CLARIFY 反问轮次限制+超时管理 | Phase 1 (V1.1) | 需要 session 状态存储，MVP 仅需产出反问内容 |
| D-03 | 审计日志 SHA-256 链式防篡改 | V2 | 单机 SQLite 下防篡改价值有限，保留 prev_record_hash 字段填占位值 |
| D-04 | TOCTOU 校验-下发间竞态检测 | V2 | SRS 已标注"仅记录不改变判决"，MVP 单请求窗口 < 300ms |
| D-05 | 注入检测高级模式（Unicode 规范化、homoglyph、零宽字符） | Phase 1 (V1.1) | MVP 仅需 3 种基础模式 |
| D-06 | Phase 1 的 4 条 L2 规则（H-PHY-005, H-REG-001, H-REG-003, H-RES-004） | Phase 1 (V1.1) | MVP 仅 3 条核心规则 |
| D-07 | Phase 2 的 11 条 L2 规则 | V2 | 完整覆盖需要更多 KB 数据支持 |
| D-08 | 独立 HTTP/gRPC 服务部署 | V2 | MVP 函数调用模式，V2 独立服务化 |
| D-09 | PostgreSQL + PostGIS + pgvector 迁移 | V2 | MVP 用 SQLite + shapely |
| D-10 | 规则热更新（PG NOTIFY / 文件监听） | V2 | MVP 规则随代码部署，重启更新 |
| D-11 | 速率限制和熔断器 | V2 | MVP 10 QPS 由上游管控 |
| D-12 | 置信度公式重构（从 0 起始的加分模型） | V2 | 改动影响面大，MVP 先接受当前扣分模型 |
| D-13 | 多设备空域冲突检测 | V2 | 需跨请求飞行计划注册表 + 乐观锁 |
| D-14 | raw_user_text 强制脱敏 | V2 | 根据合规要求决定 |
| D-15 | 完整错误码枚举目录 | V2 | MVP 用字符串 reason 描述错误 |
| D-16 | L2 规则引擎整体崩溃降级 | V2 | 当前硬超时兜底足够 |
| D-17 | Prometheus 指标暴露 | V2 | MVP 通过日志和测试验证 |

---

## 附录 B: 风险清单

| 编号 | 风险 | 影响 | 缓解 |
|------|------|------|------|
| R-01 | shapely 在 Windows 上安装失败 | L2 禁飞区规则无法开发 | conda 安装备选；降级方案为纯 Python 射线法 |
| R-02 | python-Levenshtein 在 Windows 编译失败 | 模糊匹配不可用 | 降级为纯 Python difflib（慢但可用） |
| R-03 | SQLite 外键约束默认不开启 | 种子数据引用完整性问题 | 连接初始化时执行 PRAGMA foreign_keys = ON |
| R-04 | 规则表达式 AST 求值器过于复杂 | 规则引擎开发延期 | 初期仅支持简单比较（a.b >= c.d * N），复杂表达式用 Python 函数实现 |
| R-05 | Mock 数据不够真实 | 测试通过但实际场景表现差 | 基于种子数据构造；覆盖 SRS 验收条件中枚举的违反场景 |
| R-06 | 置信度边界条件处理不当 | 判决偏差 | Phase 3 回归测试专门覆盖 0.85/0.70/0.50/0.30 边界值 |

---

**文档结束**
