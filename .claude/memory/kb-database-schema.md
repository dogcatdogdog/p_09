---
name: kb-database-schema
description: 校验中间件 KB 数据库 Schema 设计 — 19 张表，1640 行 DDL，含 MVP(SQLite) 和完整版(PostgreSQL+PostGIS+pgvector) 双路径
metadata:
  type: project
---

# KB 数据库 Schema 设计 V1

完整 DDL 文件: `D:\9_p\docs\kb-database-schema.sql` (1640 行)

## 设计决策

1. **统一实体字段模式**: 每张实体表都有 `id, name, status, description, metadata_json, created_at, updated_at`，L1 校验器泛型处理
2. **WAYPOINT 嵌入 JSON** (MVP) → 独立表 + PostGIS (完整版)
3. **兼容性通过两张表**: `entity_relationships`(通用多对多) + `firmware_compatibility`(版本比较)
4. **嵌入向量分离**: `entity_embeddings` 独立表，启动时加载到 FAISS，不与实体主表耦合
5. **MVP 用 SQLite**，完整版迁移到 PostgreSQL + PostGIS + pgvector
6. **COMPONENT 和 MAINTENANCE_RECORD 暂不加入**，待 PHM 模块接入时扩展

## 表清单 (19 张)

### 核心实体表 (10)
- device — 无人机设备 (25+ 字段: 标识、状态、性能参数、通信、法规)
- route — 航线 (含 waypoints_json、bbox、起降点、难度)
- mission_zone — 巡检区域 (含 boundary_json、通信覆盖)
- airport — 起降点 (含坐标、跑道、气象限制)
- personnel — 人员 (含资质等级、联系方式)
- sensor — 传感器 (含类型、性能参数、工作条件)
- payload — 载荷 (含重量、功耗、挂载接口)
- algorithm — 算法模型 (含推理时间、硬件需求)
- task — 任务 (含参数模板、安全等级)
- no_fly_zones — 禁飞区 (含 3D 边界、时效性、优先级)

### 辅助表 (6)
- entity_aliases — 实体别名 (模糊匹配加速)
- entity_embeddings — BGE-M3 1024维向量
- entity_relationships — 通用实体关联 (设备-载荷/航线-区域/人员-资质)
- rules — L2 约束规则定义 (14 条种子数据)
- flight_plans — 飞行计划注册表 (时空冲突检测)
- firmware_compatibility — 固件-载荷-设备兼容矩阵

### 系统表 (3)
- kb_version — KB 版本快照 (保证校验可复现)
- audit_log — 校验审计日志
- (索引体系)

## MVP vs 完整版差异

| 能力 | MVP (SQLite) | 完整版 (PostgreSQL) |
|------|-------------|---------------------|
| 空间查询 | Python shapely + bbox 预筛选 | PostGIS ST_Intersects/ST_DWithin |
| 模糊匹配 | Python Levenshtein + entity_aliases 前缀索引 | pg_trgm GIN + similarity() |
| 语义搜索 | FAISS in-memory IndexFlatIP | pgvector IVFFlat/HNSW |
| 飞行计划冲突 | SQL 时间重叠 + Python bbox | PostGIS GiST + EXCLUDE 约束 |
| 嵌入存储 | entity_embeddings.embedding_json (TEXT) | 实体表 .embedding VECTOR(1024) |

## 种子数据

50+ 条 INSERT，对齐现有 VALID_DEVICES = ["UAV-001", "UAV-002", "UAV-005", "UAV-008"] 和 3 条航线，覆盖所有 9 种实体类型 + 别名 + 关系 + 14 条 L2 规则 + 禁飞区 + 固件兼容记录。
