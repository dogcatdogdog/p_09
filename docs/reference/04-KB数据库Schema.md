# KB 数据库 Schema

完整 DDL: `D:\9_p\docs\kb-database-schema.sql` (1640 行, 19 张表)

## 表清单

### 核心实体表 (10)
device, route, mission_zone, airport, personnel, sensor, payload, algorithm, task, no_fly_zones

### 辅助表 (6)
entity_aliases, entity_embeddings, entity_relationships, rules, flight_plans, firmware_compatibility

### 系统表 (3)
kb_version, audit_log, 索引体系

## 统一实体字段模式
每张实体表: `id, name, status, description, metadata_json, created_at, updated_at`
→ L1 校验器泛型处理任意实体类型

## 关键设计
- WAYPOINT 嵌入 JSON (MVP) → 独立表+PostGIS (完整版)
- 兼容性: entity_relationships(通用) + firmware_compatibility(版本)
- 嵌入向量: entity_embeddings 独立表 → 启动时加载 FAISS
- COMPONENT 和 MAINTENANCE_RECORD 暂不加入（PHM 接入时扩展）
- 种子数据 50+ 条，对齐现有 4 设备 + 3 航线

## MVP vs 完整版

| 能力 | MVP | 完整版 |
|------|-----|--------|
| 空间查询 | Python shapely + bbox | PostGIS |
| 模糊匹配 | Python Levenshtein + aliases | pg_trgm GIN |
| 语义搜索 | FAISS IndexFlatIP | pgvector HNSW |
| 飞行计划冲突 | SQL 时间重叠 + Python bbox | PostGIS GiST + EXCLUDE |
| 嵌入存储 | embedding_json (TEXT) | VECTOR(1024) |
