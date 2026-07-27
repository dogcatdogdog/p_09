-- ============================================================================
-- LLM 输出校验中间件 — 知识库 (KB) 数据库 Schema
-- ============================================================================
-- 版本: V1.0
-- 日期: 2026-07-24
-- 设计: 数据库架构师 Agent
--
-- 文件结构:
--   PART 0 — 版本管理 & 配置
--   PART 1 — 9 种实体表 (DEVICE/ROUTE/MISSION_ZONE/AIRPORT/PERSONNEL/SENSOR/PAYLOAD/ALGORITHM/TASK)
--   PART 2 — 辅助数据结构
--           2.1 entity_aliases     — 实体别名（模糊匹配加速）
--           2.2 entity_embeddings  — BGE-M3 嵌入向量（语义匹配）
--           2.3 entity_relationships — 实体关联（设备-载荷、航线-区域等）
--           2.4 rules              — L2 约束规则定义表
--           2.5 audit_log          — 校验审计日志
--           2.6 flight_plans       — 飞行计划注册表（多机冲突检测）
--           2.7 no_fly_zones       — 禁飞区表
--           2.8 firmware_compatibility — 固件-载荷兼容性矩阵
--   PART 3 — 索引设计 (MVP vs 完整版)
--   PART 4 — MVP (SQLite) 完整 DDL
--   PART 5 — PostgreSQL + PostGIS + pgvector 迁移 DDL
--   PART 6 — 嵌入向量存储方案
--   PART 7 — 示例种子数据
-- ============================================================================

-- ============================================================================
-- PART 0: 版本管理表
-- ============================================================================

-- kb_version: 记录 KB 数据版本，每次批量更新时递增
-- 用于 ValidationOutput.version_info.kb_version，确保校验可复现
CREATE TABLE IF NOT EXISTS kb_version (
    version_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    version_tag   TEXT    NOT NULL UNIQUE,  -- e.g. "kb20260724.1"
    description   TEXT,                     -- e.g. "初始化 9 种实体种子数据"
    entity_counts TEXT,                     -- JSON: {"DEVICE":12, "ROUTE":8, ...}
    created_at    TEXT    NOT NULL DEFAULT (datetime('now'))
);


-- ============================================================================
-- PART 1: 9 种实体表
-- ============================================================================
-- 设计准则:
--   1. 每个表必有 id (规范标识符, PK), name (人类可读), status (L1 状态校验),
--      description (BGE-M3 嵌入源文本), metadata_json (扩展字段),
--      created_at, updated_at (审计)
--   2. L1 字段: id, name, status, aliases(→entity_aliases), description
--   3. L2 字段: 用于跨参数规则约束（如 max_range >= route_distance）
--   4. 模糊匹配: entity_aliases 表 + description 嵌入向量
--   5. 状态枚举统一: active | inactive | maintenance | retired | suspended
--      不同实体可能只使用子集

-- ---------------------------------------------------------------------------
-- 1.1 DEVICE — 无人机设备
-- ---------------------------------------------------------------------------
-- L1 校验场景: 设备是否存在? 是否可用? 是否在线?
-- L2 校验场景: 设备航程 >= 航线长度? 电池续航 >= 任务耗时 + RTH 裕度?
--              载荷重量 <= 设备最大载荷? 设备是否支持 BVLOS? RTK 是否可用?
CREATE TABLE IF NOT EXISTS device (
    -- ====== 标识与名称 (L1 精确/模糊匹配) ======
    id                TEXT PRIMARY KEY,       -- 规范 ID，如 "UAV-001"
    name              TEXT NOT NULL,          -- 人类可读名，如 "DJI M300 RTK #1"
    model             TEXT NOT NULL,          -- 设备型号，如 "DJI-M300-RTK"
    serial_number     TEXT,                   -- 制造商序列号（唯一）

    -- ====== 状态 (L1 存在性+可用性校验) ======
    status            TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'maintenance', 'offline', 'retired')),
    -- active:      可派遣
    -- maintenance: 维修中，不可派遣 → L1 HARD_FAIL
    -- offline:     离线（通信中断），不可派遣 → L1 HARD_FAIL
    -- retired:     已退役 → L1 HARD_FAIL

    -- ====== 性能参数 (L2 跨参数约束) ======
    max_range_m              REAL,            -- 最大航程 (米)，含安全裕度
    max_endurance_s          REAL,            -- 最大续航 (秒)
    max_speed_ms             REAL,            -- 最大速度 (m/s)
    max_altitude_m           REAL,            -- 最大飞行高度 (米)，通常 500m (法规) 或更低
    max_payload_kg           REAL,            -- 最大载荷重量 (kg)
    battery_capacity_wh      REAL,            -- 电池容量 (Wh)
    rth_margin_percent       REAL DEFAULT 25.0, -- RTH 返航电量安全裕度 (%)
    min_operating_battery_percent REAL DEFAULT 15.0, -- 最低可执行任务电量 (%)
    wind_resistance_ms       REAL,            -- 抗风等级 (m/s)
    operating_temp_min_c     REAL,            -- 工作温度最低 (℃)
    operating_temp_max_c     REAL,            -- 工作温度最高 (℃)

    -- ====== 能力标志 (L2 约束) ======
    rtk_capable         INTEGER NOT NULL DEFAULT 0,  -- 0/1, RTK 厘米级定位
    bvlos_capable       INTEGER NOT NULL DEFAULT 0,  -- 0/1, 超视距飞行
    night_flight_capable INTEGER NOT NULL DEFAULT 0, -- 0/1, 夜间飞行
    ip_rating           TEXT,              -- 防护等级, "IP43"/"IP55"
    communication_type  TEXT NOT NULL DEFAULT 'RF',   -- RF/4G/5G/satellite
    max_control_distance_m REAL,           -- 最大通信距离

    -- ====== 固件 ======
    firmware_version    TEXT,              -- 当前固件版本

    -- ====== 归属 ======
    home_airport_id     TEXT,              -- 常驻起降点 FK → airport.id
    responsible_personnel_id TEXT,         -- 责任飞手 FK → personnel.id

    -- ====== 模糊匹配 & 嵌入 (L1) ======
    -- aliases 不存 JSON 列，统一走 entity_aliases 表
    description         TEXT,              -- 完整描述文本，BGE-M3 嵌入的源文本

    -- ====== 扩展 & 审计 ======
    metadata_json       TEXT DEFAULT '{}', -- 扩展元数据 JSON
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);


-- ---------------------------------------------------------------------------
-- 1.2 ROUTE — 航线
-- ---------------------------------------------------------------------------
-- L1 校验场景: 航线是否存在? 是否启用?
-- L2 校验场景: 航线总距离 <= 设备最大航程? 航线高度 <= 设备最大高度?
--              航线是否穿越禁飞区? 航线起降点是否一致?
CREATE TABLE IF NOT EXISTS route (
    -- ====== 标识与名称 ======
    id                TEXT PRIMARY KEY,       -- "ROUTE-R3"
    name              TEXT NOT NULL,          -- "R-3 东部海岸巡检航线"

    -- ====== 状态 ======
    status            TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'inactive', 'maintenance')),
    -- active:      可分配
    -- inactive:    临时停用（天气/管制）
    -- maintenance: 航线维护中

    -- ====== 几何参数 (L2 空间约束) ======
    total_distance_m        REAL NOT NULL,    -- 航线总长度 (米)
    estimated_duration_s    REAL,             -- 预估飞行时长 (秒)
    max_altitude_m          REAL,             -- 航线最高点
    min_altitude_m          REAL,             -- 航线最低点（AGL）

    -- ====== 起降点 ======
    departure_airport_id    TEXT,             -- FK → airport.id
    arrival_airport_id      TEXT,             -- FK → airport.id（同机场则为起降同点）

    -- ====== 航点数据 (存储为 JSON 文本; MVP 阶段在 Python 层反序列化) ======
    waypoints_json          TEXT NOT NULL DEFAULT '[]',
    -- 格式: [{"order":1, "lat":31.2304, "lng":121.4737, "alt_m":100, "action":"hover"}, ...]
    -- 坐标系统始终为 WGS84

    -- ====== 边界框 (L2 空间索引 — MVP 用 min/max 列; 完整版用 PostGIS geometry) ======
    bbox_min_lat REAL, bbox_max_lat REAL,
    bbox_min_lng REAL, bbox_max_lng REAL,

    -- ====== 难度/要求 ======
    difficulty_level   TEXT NOT NULL DEFAULT 'medium'
                       CHECK (difficulty_level IN ('easy', 'medium', 'hard', 'extreme')),
    requires_rtk       INTEGER NOT NULL DEFAULT 0,
    requires_bvlos     INTEGER NOT NULL DEFAULT 0,
    requires_night     INTEGER NOT NULL DEFAULT 0,

    -- ====== 关联巡检区域 ======
    mission_zone_id    TEXT,                 -- FK → mission_zone.id

    -- ====== 模糊匹配 ======
    description        TEXT,

    -- ====== 扩展 & 审计 ======
    metadata_json      TEXT DEFAULT '{}',
    created_at         TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at         TEXT NOT NULL DEFAULT (datetime('now'))
);


-- ---------------------------------------------------------------------------
-- 1.3 MISSION_ZONE — 巡检区域
-- ---------------------------------------------------------------------------
-- L1 校验场景: 区域是否存在? 是否激活?
-- L2 校验场景: 航线是否在区域内? 区域内是否有禁飞子区?
--              区域通信覆盖是否满足任务需求?
CREATE TABLE IF NOT EXISTS mission_zone (
    -- ====== 标识与名称 ======
    id                TEXT PRIMARY KEY,       -- "ZONE-01"
    name              TEXT NOT NULL,          -- "东部海岸电力走廊 A 段"

    -- ====== 状态 ======
    status            TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'inactive', 'restricted')),
    -- restricted: 临时限制（军事活动/重大活动）

    -- ====== 区域属性 ======
    area_type         TEXT NOT NULL           -- powerline/pipeline/solar_farm/wind_farm/building/custom
                      CHECK (area_type IN (
                          'powerline', 'pipeline', 'solar_farm',
                          'wind_farm', 'building', 'substation', 'custom'
                      )),
    area_sqm          REAL,                  -- 面积 (平方米)

    -- ====== 几何边界 (MVP: 用 bbox + waypoints_json; 完整版: PostGIS geometry) ======
    boundary_json     TEXT NOT NULL DEFAULT '[]',
    -- GeoJSON Polygon 坐标数组（WGS84）
    bbox_min_lat REAL, bbox_max_lat REAL,
    bbox_min_lng REAL, bbox_max_lng REAL,

    -- ====== 高度约束 ======
    altitude_min_m    REAL,                  -- 区域最低巡检高度
    altitude_max_m    REAL,                  -- 区域最高巡检高度

    -- ====== 风险 ======
    risk_level        TEXT NOT NULL DEFAULT 'low'
                      CHECK (risk_level IN ('low', 'medium', 'high', 'critical')),

    -- ====== 通信 & 定位 ======
    communication_coverage TEXT NOT NULL DEFAULT 'partial'
                           CHECK (communication_coverage IN ('full', 'partial', 'none')),
    requires_rtk      INTEGER NOT NULL DEFAULT 0,
    requires_bvlos    INTEGER NOT NULL DEFAULT 0,

    -- ====== 关联 ======
    nearest_airport_id TEXT,                 -- 最近起降点 FK → airport.id

    -- ====== 模糊匹配 ======
    description       TEXT,

    -- ====== 扩展 & 审计 ======
    metadata_json     TEXT DEFAULT '{}',
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);


-- ---------------------------------------------------------------------------
-- 1.4 AIRPORT — 起降点 (含移动起降平台)
-- ---------------------------------------------------------------------------
-- L1 校验场景: 起降点是否存在? 是否可用?
-- L2 校验场景: 起降点是否支持该设备型号? 同时可容纳几台?
--              起降点是否在航线起始范围内?
CREATE TABLE IF NOT EXISTS airport (
    -- ====== 标识与名称 ======
    id                TEXT PRIMARY KEY,       -- "AP-001"
    name              TEXT NOT NULL,          -- "东部基地 1 号起降点"

    -- ====== 状态 ======
    status            TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'inactive', 'maintenance')),

    -- ====== 位置 ======
    latitude          REAL NOT NULL,          -- WGS84 纬度
    longitude         REAL NOT NULL,          -- WGS84 经度
    altitude_m        REAL,                   -- 海拔高度 (米)

    -- ====== 类型 ======
    airport_type      TEXT NOT NULL DEFAULT 'fixed'
                      CHECK (airport_type IN ('fixed', 'portable', 'boat', 'vehicle')),

    -- ====== 容量 & 支持 ======
    max_concurrent_drones INTEGER DEFAULT 1,  -- 同时起降最大数量
    supported_models_json  TEXT DEFAULT '[]', -- JSON: ["DJI-M300-RTK", "DJI-Mavic3E"]

    -- ====== 基础设施 ======
    has_rtk_base_station  INTEGER NOT NULL DEFAULT 0,
    has_charging_station  INTEGER NOT NULL DEFAULT 0,
    has_weather_station   INTEGER NOT NULL DEFAULT 0,
    has_4g_coverage       INTEGER NOT NULL DEFAULT 0,
    has_5g_coverage       INTEGER NOT NULL DEFAULT 0,

    -- ====== 模糊匹配 ======
    description       TEXT,

    -- ====== 扩展 & 审计 ======
    metadata_json     TEXT DEFAULT '{}',
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);


-- ---------------------------------------------------------------------------
-- 1.5 PERSONNEL — 人员 (飞手、观察员、指挥员)
-- ---------------------------------------------------------------------------
-- L1 校验场景: 人员是否存在? 是否在岗?
-- L2 校验场景: 人员是否持有所需资质? 是否认证该设备型号?
--              人员同时管理无人机数量是否超限?
CREATE TABLE IF NOT EXISTS personnel (
    -- ====== 标识与名称 ======
    id                TEXT PRIMARY KEY,       -- "P-001"
    name              TEXT NOT NULL,          -- "张三"

    -- ====== 状态 ======
    status            TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'inactive', 'suspended')),

    -- ====== 角色 & 资质 ======
    role              TEXT NOT NULL DEFAULT 'pilot'
                      CHECK (role IN ('pilot', 'observer', 'commander', 'inspector')),
    license_level     TEXT NOT NULL DEFAULT 'certified'
                      CHECK (license_level IN ('student', 'certified', 'instructor')),
    -- 资质证书列表 — 存储为 JSON
    certifications_json   TEXT DEFAULT '[]',
    -- 例: [{"type":"CAAC_UAV_PILOT","level":"III","expiry":"2027-06-01"},
    --      {"type":"NIGHT_FLIGHT","expiry":"2026-12-31"}]
    device_certifications_json TEXT DEFAULT '[]',
    -- 认证的设备型号: ["DJI-M300-RTK", "DJI-Mavic3E"]

    -- ====== 操作限制 ======
    max_concurrent_drones   INTEGER DEFAULT 1,  -- 最多同时操控几台

    -- ====== 联系 ======
    contact_phone       TEXT,

    -- ====== 模糊匹配 ======
    description         TEXT,

    -- ====== 扩展 & 审计 ======
    metadata_json       TEXT DEFAULT '{}',
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);


-- ---------------------------------------------------------------------------
-- 1.6 SENSOR — 传感器
-- ---------------------------------------------------------------------------
-- L1 校验场景: 传感器是否存在? 是否可用/在校准期?
-- L2 校验场景: 传感器是否兼容指定设备? 是否满足算法分辨率要求?
CREATE TABLE IF NOT EXISTS sensor (
    -- ====== 标识与名称 ======
    id                TEXT PRIMARY KEY,       -- "S-001"
    name              TEXT NOT NULL,          -- "H20T 热成像云台"

    -- ====== 状态 ======
    status            TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'calibration', 'repair', 'inactive')),

    -- ====== 类型 & 型号 ======
    sensor_type       TEXT NOT NULL
                      CHECK (sensor_type IN (
                          'visible_rgb', 'thermal_ir', 'multispectral',
                          'lidar', 'ultrasonic', 'gas', 'radiation'
                      )),
    model             TEXT NOT NULL,

    -- ====== 兼容性 ======
    compatible_devices_json  TEXT DEFAULT '[]',   -- 适配设备型号
    compatible_payloads_json TEXT DEFAULT '[]',   -- 适配载荷

    -- ====== 技术参数 ======
    resolution        TEXT,               -- "1920x1080" or "640x512"
    frame_rate        REAL,               -- fps
    focal_length_mm   REAL,               -- 焦距
    field_of_view_deg REAL,               -- 视场角
    weight_g          REAL,               -- 重量 (克)
    power_consumption_w REAL,             -- 功耗 (W)
    min_operating_distance_m REAL,        -- 最小工作距离
    max_operating_distance_m REAL,        -- 最大工作距离（仅对 LiDAR/超声波有意义）

    -- ====== 模糊匹配 ======
    description       TEXT,

    -- ====== 扩展 & 审计 ======
    metadata_json     TEXT DEFAULT '{}',
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);


-- ---------------------------------------------------------------------------
-- 1.7 PAYLOAD — 载荷
-- ---------------------------------------------------------------------------
-- L1 校验场景: 载荷是否存在? 是否可用?
-- L2 校验场景: 载荷重量 <= 设备最大载荷? 载荷功耗是否在设备供电范围内?
--              载荷是否要求特定传感器（如相机云台要求 RGB 传感器）?
CREATE TABLE IF NOT EXISTS payload (
    -- ====== 标识与名称 ======
    id                TEXT PRIMARY KEY,       -- "PLD-001"
    name              TEXT NOT NULL,          -- "H20T 四合一云台"

    -- ====== 状态 ======
    status            TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'maintenance', 'inactive')),

    -- ====== 类型 & 型号 ======
    payload_type      TEXT NOT NULL
                      CHECK (payload_type IN (
                          'camera', 'gimbal', 'speaker', 'delivery_box',
                          'gas_detector', 'parachute', 'spotlight', 'other'
                      )),
    model             TEXT NOT NULL,

    -- ====== 物理参数 ======
    weight_kg              REAL NOT NULL,      -- 重量 (kg) — L2: vs device.max_payload_kg
    dimensions_mm_json     TEXT DEFAULT '{}',  -- {"length":100,"width":80,"height":120}

    -- ====== 兼容性 ======
    compatible_devices_json TEXT DEFAULT '[]',  -- 适配设备型号列表
    required_sensor_ids_json TEXT DEFAULT '[]', -- 必需的传感器 ID 列表

    -- ====== 电气 ======
    power_consumption_w    REAL,               -- 功耗 (W) — L2: 设备供电是否充足

    -- ====== 模糊匹配 ======
    description       TEXT,

    -- ====== 扩展 & 审计 ======
    metadata_json     TEXT DEFAULT '{}',
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);


-- ---------------------------------------------------------------------------
-- 1.8 ALGORITHM — 算法/检测模型
-- ---------------------------------------------------------------------------
-- L1 校验场景: 算法是否存在? 版本是否可用?
-- L2 校验场景: 算法要求的传感器类型是否被满足? 分辨率是否达标?
--              算法推理延迟是否在任务时效内?
CREATE TABLE IF NOT EXISTS algorithm (
    -- ====== 标识与名称 ======
    id                TEXT PRIMARY KEY,       -- "ALG-001"
    name              TEXT NOT NULL,          -- "绝缘子缺陷检测 v2"

    -- ====== 状态 ======
    status            TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'deprecated', 'inactive')),

    -- ====== 类型 & 版本 ======
    algorithm_type    TEXT NOT NULL
                      CHECK (algorithm_type IN (
                          'object_detection', 'anomaly_detection', 'classification',
                          'tracking', 'segmentation', 'change_detection'
                      )),
    model_architecture TEXT,                  -- "YOLOv8", "ResNet50", "ViT-B"
    version           TEXT NOT NULL,          -- "2.1.0"

    -- ====== 传感器依赖 (L2 约束) ======
    required_sensor_types_json TEXT DEFAULT '[]',
    -- ["visible_rgb", "thermal_ir"] — 算法同时需要可见光和红外
    min_resolution    TEXT,                  -- "1280x720" — 最低分辨率要求

    -- ====== 硬件 & 性能 ======
    compatible_hardware_json TEXT DEFAULT '[]',  -- ["GPU-NVIDIA-A100", "GPU-NVIDIA-Orin"]
    inference_time_ms REAL,                  -- 单帧推理延迟 (ms)
    accuracy         REAL,                   -- mAP / IoU / F1 (取决于算法类型)

    -- ====== 模糊匹配 ======
    description      TEXT,

    -- ====== 扩展 & 审计 ======
    metadata_json    TEXT DEFAULT '{}',
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
);


-- ---------------------------------------------------------------------------
-- 1.9 TASK — 任务
-- ---------------------------------------------------------------------------
-- L1 校验场景: 引用的任务是否存在? 状态是否允许修改?
-- L2 校验场景: 同一设备是否有时间冲突的任务? 任务优先级是否合理?
CREATE TABLE IF NOT EXISTS task (
    -- ====== 标识与名称 ======
    id                TEXT PRIMARY KEY,       -- "TASK-20260724-001"
    name              TEXT NOT NULL,          -- "2026-07-24 东部海岸线巡检"

    -- ====== 状态 ======
    status            TEXT NOT NULL DEFAULT 'created'
                      CHECK (status IN (
                          'created', 'planned', 'approved',
                          'executing', 'completed', 'failed', 'cancelled'
                      )),
    task_type         TEXT NOT NULL
                      CHECK (task_type IN (
                          'inspection', 'patrol', 'mapping',
                          'emergency', 'training', 'maintenance'
                      )),

    -- ====== 关联实体 ======
    device_id         TEXT,                  -- FK → device.id
    route_id          TEXT,                  -- FK → route.id
    mission_zone_id   TEXT,                  -- FK → mission_zone.id
    airport_id        TEXT,                  -- FK → airport.id (起降点)
    payload_id        TEXT,                  -- FK → payload.id
    algorithm_id      TEXT,                  -- FK → algorithm.id
    pilot_id          TEXT,                  -- FK → personnel.id
    observer_id       TEXT,                  -- FK → personnel.id

    -- ====== 时间 ======
    scheduled_start   TEXT,                  -- ISO 8601
    scheduled_end     TEXT,                  -- ISO 8601
    actual_start      TEXT,                  -- ISO 8601
    actual_end        TEXT,                  -- ISO 8601

    -- ====== 优先级 ======
    priority          TEXT NOT NULL DEFAULT 'normal'
                      CHECK (priority IN ('low', 'normal', 'high', 'critical')),

    -- ====== 模糊匹配 ======
    description       TEXT,

    -- ====== 扩展 & 审计 ======
    metadata_json     TEXT DEFAULT '{}',
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);


-- ============================================================================
-- PART 2: 辅助数据结构
-- ============================================================================

-- ---------------------------------------------------------------------------
-- 2.1 entity_aliases — 实体别名表 (模糊匹配加速)
-- ---------------------------------------------------------------------------
-- 设计意图:
--   实体有简称、编号、曾用名等变体。模糊匹配时先在此表做前缀/子串筛选，
--   大幅缩小 Levenshtein 计算范围。比在实体表 JSON 列里扫描效率高得多。
--
-- 使用模式:
--   L1 EntityExistValidator:
--     1. 精确匹配 → 查实体主表 id = ? OR entity_aliases.alias = ?
--     2. 不命中 → SELECT alias FROM entity_aliases WHERE entity_type = ?
--                 → Python 侧 Levenshtein 排序 → 返回 top-k 候选
--     3. 仍不命中 → BGE-M3 语义向量匹配 (查 entity_embeddings)
CREATE TABLE IF NOT EXISTS entity_aliases (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type     TEXT NOT NULL,          -- DEVICE/ROUTE/MISSION_ZONE/AIRPORT/...
    entity_id       TEXT NOT NULL,          -- 关联实体主键
    alias           TEXT NOT NULL,          -- 别名文本
    alias_type      TEXT NOT NULL DEFAULT 'abbreviation'
                    CHECK (alias_type IN (
                        'abbreviation',     -- 缩写: "M300" for "DJI-M300-RTK"
                        'code',             -- 编码: "R3" for "ROUTE-R3"
                        'legacy',           -- 历史名称
                        'common',           -- 常用称呼
                        'pinyin',           -- 拼音/音译
                        'other'
                    )),
    is_primary      INTEGER NOT NULL DEFAULT 0,  -- 1 = 首选名称
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),

    UNIQUE (entity_type, entity_id, alias)
);

-- 覆盖索引：按实体类型 + 别名前缀快速检索候选集
CREATE INDEX IF NOT EXISTS idx_aliases_lookup
    ON entity_aliases (entity_type, alias);


-- ---------------------------------------------------------------------------
-- 2.2 entity_embeddings — BGE-M3 嵌入向量 (语义匹配)
-- ---------------------------------------------------------------------------
-- 设计意图:
--   SQLite MVP 阶段: 此表仅存储 "嵌入源文本" (source_text) 和 "嵌入向量 JSON 文本"
--   → 服务启动时全部加载到 FAISS 内存索引
--   → 校验时在 FAISS 中搜索，不查此表
--
--   PostgreSQL + pgvector 阶段: 直接使用 vector(1024) 列做 ANN 检索
--
-- source_text 构建规则 (用于 BGE-M3 tokenizer):
--   f"[{entity_type}] {name}: {description}"
--   例: "[DEVICE] DJI M300 RTK #1: 大疆经纬 M300 RTK 多旋翼无人机，最大航程 15km..."
--
-- 策略: 每个实体存储 2 条嵌入记录:
--   1. embedding_version='v1' — source_text 基于 name + description
--   2. embedding_version='v2' — source_text 基于 name + description + aliases (更丰富)
CREATE TABLE IF NOT EXISTS entity_embeddings (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type       TEXT NOT NULL,
    entity_id         TEXT NOT NULL,
    embedding_version TEXT NOT NULL DEFAULT 'v1',   -- 嵌入版本 (用于 A/B 测试)
    source_text       TEXT NOT NULL,                -- 嵌入计算的输入文本 (可追溯、可复现)
    embedding_json    TEXT,                         -- JSON 浮点数组 [0.123, -0.456, ...] (MVP)
    -- PostgreSQL 迁移时替换为: embedding vector(1024)
    model_name        TEXT NOT NULL DEFAULT 'BAAI/bge-m3',
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),

    UNIQUE (entity_type, entity_id, embedding_version)
);

-- 用于按实体类型+ID 快速加载嵌入向量到 FAISS
CREATE INDEX IF NOT EXISTS idx_embeddings_entity
    ON entity_embeddings (entity_type, entity_id);


-- ---------------------------------------------------------------------------
-- 2.3 entity_relationships — 实体关联表
-- ---------------------------------------------------------------------------
-- 设计意图:
--   表达实体间的实际部署关联关系，支持 L1 按关系查询、L2 兼容性校验。
--   例:
--     - "UAV-003 当前搭载 PLD-005" (device ↔ payload)
--     - "S-001 安装在 PLD-005 上" (sensor ↔ payload)
--     - "ROUTE-R3 位于 ZONE-01 内" (route ↔ zone)
--     - "P-002 认证操作 UAV-003" (personnel ↔ device)
--     - "ALG-001 依赖 S-001 和 S-002" (algorithm ↔ sensor)
--
--   relationship_type 定义:
--     carries         — 设备 搭载 载荷
--     mounts          — 载荷 安装 传感器
--     located_in      — 航线/区域 位于 区域
--     certified_for   — 人员 认证操作 设备
--     based_at        — 设备 常驻于 起降点
--     depends_on      — 算法 依赖 传感器
--     assigned_to     — 任务 分配给 人员
--     uses            — 任务 使用 设备/航线/载荷/算法
CREATE TABLE IF NOT EXISTS entity_relationships (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    source_entity_type     TEXT NOT NULL,
    source_entity_id       TEXT NOT NULL,
    relationship_type      TEXT NOT NULL
                           CHECK (relationship_type IN (
                               'carries', 'mounts', 'located_in',
                               'certified_for', 'based_at', 'depends_on',
                               'assigned_to', 'uses', 'contains', 'adjacent_to'
                           )),
    target_entity_type     TEXT NOT NULL,
    target_entity_id       TEXT NOT NULL,
    -- 附加属性
    is_current             INTEGER NOT NULL DEFAULT 1,  -- 是否为当前有效关系 (0=历史)
    effective_from         TEXT,                        -- ISO 8601 生效时间
    effective_until        TEXT,                        -- ISO 8601 失效时间
    properties_json        TEXT DEFAULT '{}',           -- {"mount_position":"bottom","priority":1}
    created_at             TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at             TEXT NOT NULL DEFAULT (datetime('now')),

    UNIQUE (source_entity_type, source_entity_id, relationship_type,
            target_entity_type, target_entity_id, effective_from)
);

-- 按源实体查关联 (如查某设备搭载了哪些载荷)
CREATE INDEX IF NOT EXISTS idx_rel_source
    ON entity_relationships (source_entity_type, source_entity_id, is_current);

-- 按目标实体查关联 (如查某载荷被哪些设备搭载)
CREATE INDEX IF NOT EXISTS idx_rel_target
    ON entity_relationships (target_entity_type, target_entity_id, is_current);

-- 按关系类型查 (如查所有 "certified_for" 关系)
CREATE INDEX IF NOT EXISTS idx_rel_type
    ON entity_relationships (relationship_type, is_current);


-- ---------------------------------------------------------------------------
-- 2.4 rules — L2 约束规则定义表
-- ---------------------------------------------------------------------------
-- 设计意图:
--   定义 L2 层所有跨参数约束规则。规则评估在 Python 层执行 (MVP: Python 函数;
--   完整版: JSONLogic 解释器)，此表存储规则元数据和控制参数。
--
-- rule_id 编码规则:
--   H-xxx = HARD 约束 (违反 → REJECT)
--   S-xxx = SOFT 约束 (违反 → WARNING/降置信度)
--   C-xxx = CROSS 跨参数约束
--   G-xxx = GEO 空间/地理约束
--
-- 默认规则集 (14+ 条)：
--   H-001: 设备必须在线且可用 (status=active)
--   H-002: 设备最大航程 >= 航线总距离 * (1 + RTH 裕度)
--   H-003: 设备剩余电量 >= 任务消耗 + RTH 裕度 + 安全底量
--   H-004: 载荷重量 <= 设备最大载荷
--   H-010: 禁飞区禁止进入
--   S-001: 设备固件版本过旧 (警告但不阻断)
--   S-002: 传感器距上次校准超过 N 天
--   C-001: 航线起降点与设备常驻机场一致 (或显式声明不一致)
--   C-002: 载荷所需的传感器均已安装且可用
--   C-003: 算法所需的传感器类型与已安装传感器匹配
--   C-004: 人员具备设备型号的认证资质
--   C-005: 人员同时操控无人机数量不超过上限
--   G-001: 航线 bbox 与禁飞区有交集 → HARD_FAIL
--   G-002: BVLOS 航线但设备不支持 BVLOS → HARD_FAIL
CREATE TABLE IF NOT EXISTS rules (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id             TEXT NOT NULL UNIQUE,     -- "H-002"
    name                TEXT NOT NULL,            -- "device_range_sufficient"
    description         TEXT NOT NULL,            -- 人类可读规则描述
    layer               TEXT NOT NULL DEFAULT 'L2'
                        CHECK (layer IN ('L1', 'L2')),
    category            TEXT NOT NULL DEFAULT 'capability'
                        CHECK (category IN (
                            'capability',         -- 能力-任务匹配
                            'compatibility',      -- 兼容性矩阵
                            'spatial',            -- 空间/地理约束
                            'temporal',           -- 时间/冲突约束
                            'regulatory',         -- 法规合规
                            'safety'              -- 安全关键
                        )),
    failure_mode        TEXT NOT NULL
                        CHECK (failure_mode IN ('HARD_FAIL', 'SOFT_FAIL', 'RETRY', 'SILENT_FAIL')),
    severity            TEXT NOT NULL DEFAULT 'BLOCKER'
                        CHECK (severity IN ('BLOCKER', 'WARNING', 'INFO')),

    -- ====== 规则触发条件 ======
    -- involved_entity_types: 规则涉及哪些实体类型 → 用于规则筛选（减少无效评估）
    involved_entity_types_json TEXT NOT NULL DEFAULT '[]',
    -- 例: ["DEVICE", "ROUTE"] — 表示只有当输入同时包含 device 和 route 时才评估此规则

    -- ====== 规则逻辑 ======
    -- condition_template: 规则条件模板字符串
    --   MVP: Python eval 表达式，如 "device.max_range_m >= route.total_distance_m * 1.25"
    --   完整版: JSONLogic 规则，如 {"<=": [{"var": "route.total_distance_m"}, {"*": [{"var": "device.max_range_m"}, 0.8]}]}
    condition_template  TEXT NOT NULL,

    -- ====== 证据/错误消息 ======
    evidence_template   TEXT NOT NULL,
    -- 例: "设备 {device_id} 最大航程 {device_max_range_m}m 不足覆盖航线 {route_id} "
    --     "总距离 {route_total_distance_m}m（含 25% RTH 裕度需要 {required_range_m}m）"

    -- ====== 控制 ======
    is_active           INTEGER NOT NULL DEFAULT 1,
    priority            INTEGER NOT NULL DEFAULT 100,    -- 评估优先级 (越小越先评估)
    timeout_ms          INTEGER NOT NULL DEFAULT 50,      -- 此规则评估超时 (ms)
    retry_on_timeout    INTEGER NOT NULL DEFAULT 0,       -- 超时后是否可重试
    requires_spatial    INTEGER NOT NULL DEFAULT 0,       -- 是否需要空间计算 (PostGIS)
    requires_embedding  INTEGER NOT NULL DEFAULT 0,       -- 是否需要语义嵌入 (BGE-M3)

    -- ====== 版本管理 ======
    version             TEXT NOT NULL DEFAULT '1.0.0',
    previous_version    TEXT,                             -- 上一版本号 (用于回滚)
    deprecates_rule_id  TEXT,                             -- 替代的旧规则 ID

    -- ====== 审计 ======
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_rules_active ON rules (is_active, layer, category);


-- ---------------------------------------------------------------------------
-- 2.5 audit_log — 校验审计日志
-- ---------------------------------------------------------------------------
-- 设计意图:
--   每次校验完成后写入一条完整记录。包含:
--     - 输入快照 (raw_input_json)
--     - 输出快照 (verdict, confidence, 各层结果)
--     - 逐规则审计 (rule_traces_json) — 对齐 gateframe AuditLog
--     - 性能数据 (各层耗时)
--   用于事后复盘、规则调优、回归测试数据构建。
--
-- 保留策略:
--   MVP: 全量保留 (数据量小)
--   生产: 按时间分区，90 天热 + 归档到对象存储
CREATE TABLE IF NOT EXISTS audit_log (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id          TEXT NOT NULL UNIQUE,        -- 请求唯一标识
    session_id          TEXT,                        -- 会话 ID
    timestamp_iso8601   TEXT NOT NULL,               -- 校验完成时间

    -- ====== 判决 ======
    verdict             TEXT NOT NULL,               -- PASS/PASSED_WITH_WARNING/CLARIFY/ESCALATED/REJECTED
    overall_confidence  REAL NOT NULL,               -- 综合置信度 [0, 1]

    -- ====== 各层结果 JSON ======
    l0_result_json      TEXT NOT NULL DEFAULT '{}',
    l1_result_json      TEXT NOT NULL DEFAULT '{}',
    l2_result_json      TEXT NOT NULL DEFAULT '{}',

    -- ====== 逐实体/逐字段校验详情 ======
    entity_validations_json  TEXT,                   -- list[EntityValidation] 序列化
    failure_summary_json     TEXT,                   -- 失败摘要列表
    hallucination_flags_json TEXT,                   -- 幻觉标记

    -- ====== 逐规则审计 ======
    rule_traces_json    TEXT,                        -- list[RuleTrace] 序列化
    total_duration_ms   REAL,                        -- 总耗时
    l0_duration_ms      REAL,
    l1_duration_ms      REAL,
    l2_duration_ms      REAL,

    -- ====== 版本信息 (可复现性) ======
    kb_version          TEXT,                        -- KB 数据版本
    rule_set_version    TEXT,                        -- 规则集版本
    kb_snapshot_id      TEXT,                        -- 快照 ID (PG 事务 ID)

    -- ====== 安全 & 诊断 ======
    toctou_guard_passed INTEGER,                     -- 0/1/NULL
    early_exit_layer    TEXT,                        -- 在哪个 Layer 提前退出 (L0/L1/L2/NULL)

    -- ====== 原始输入快照 ======
    raw_input_json      TEXT,                        -- 原始 ValidationInput 序列化

    -- ====== 存储元数据 ======
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 按时间范围查询审计日志
CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_log (timestamp_iso8601);

-- 按判决类型查询
CREATE INDEX IF NOT EXISTS idx_audit_verdict ON audit_log (verdict);

-- 按请求 ID 查询
CREATE INDEX IF NOT EXISTS idx_audit_request ON audit_log (request_id);


-- ---------------------------------------------------------------------------
-- 2.6 flight_plans — 飞行计划注册表 (多机空域冲突检测)
-- ---------------------------------------------------------------------------
-- 设计意图:
--   L2 ConflictDetector 的核心数据源:
--     1. 查同一设备是否有时间重叠的任务
--     2. 查同一空域是否有多个设备同时飞行
--     3. 乐观锁: version 列用于并发注册时的冲突检测
--
-- MVP 阶段: 此表仅做 SQL 查询
-- 方案 C 完整版: 此表数据同步到内存 FlightPlanRegistry (B-Tree 索引)
--   + 乐观锁 (version 列) 保证并发安全
CREATE TABLE IF NOT EXISTS flight_plans (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id             TEXT NOT NULL UNIQUE,        -- "FP-20260724-001"

    -- ====== 关联 ======
    task_id             TEXT,                        -- 关联任务 ID
    device_id           TEXT NOT NULL,               -- 设备
    route_id            TEXT,                        -- 航线
    mission_zone_id     TEXT,                        -- 区域

    -- ====== 时间窗口 ======
    scheduled_start     TEXT NOT NULL,               -- ISO 8601
    scheduled_end       TEXT NOT NULL,               -- ISO 8601
    actual_start        TEXT,                        -- 实际起飞
    actual_end          TEXT,                        -- 实际降落

    -- ====== 空域 ======
    bounding_box_json   TEXT,                        -- GeoJSON bbox
    altitude_min_m      REAL,
    altitude_max_m      REAL,

    -- ====== 状态 ======
    status              TEXT NOT NULL DEFAULT 'planned'
                        CHECK (status IN (
                            'planned', 'approved', 'active',
                            'completed', 'aborted', 'cancelled'
                        )),

    -- ====== 优先级 (用于冲突仲裁) ======
    priority            TEXT NOT NULL DEFAULT 'normal'
                        CHECK (priority IN ('low', 'normal', 'high', 'critical')),

    -- ====== 并发控制 ======
    version             INTEGER NOT NULL DEFAULT 1,  -- 乐观锁版本号

    -- ====== 审计 ======
    created_by          TEXT,                        -- 创建人/系统
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 设备+时间冲突检测核心索引
CREATE INDEX IF NOT EXISTS idx_fp_device_time
    ON flight_plans (device_id, status, scheduled_start, scheduled_end);

-- 空域空间查询 (MVP: bbox 重叠检测在 Python 层做)
-- PostgreSQL 迁移后用 PostGIS GiST 索引替代
CREATE INDEX IF NOT EXISTS idx_fp_status_time
    ON flight_plans (status, scheduled_start, scheduled_end);


-- ---------------------------------------------------------------------------
-- 2.7 no_fly_zones — 禁飞区表
-- ---------------------------------------------------------------------------
-- 设计意图:
--   L2 GeoConstraintValidator 的核心数据源。
--   存储永久禁飞区和临时禁飞区 (NOTAM)。
--   MVP: boundary_json 存 GeoJSON，Python 层用 shapely 做空间相交检测
--   完整版: boundary_geom GEOMETRY(POLYGON, 4326)，用 PostGIS ST_Intersects
CREATE TABLE IF NOT EXISTS no_fly_zones (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    zone_id           TEXT NOT NULL UNIQUE,          -- "NFZ-001"
    name              TEXT NOT NULL,                 -- "军事禁区 A-12"
    zone_type         TEXT NOT NULL DEFAULT 'permanent'
                      CHECK (zone_type IN (
                          'permanent',        -- 永久禁飞区
                          'temporary',        -- 临时禁飞区 (NOTAM)
                          'restricted',       -- 限制飞区 (需审批)
                          'danger',           -- 危险区
                          'warning'           -- 警告区
                      )),
    boundary_json     TEXT NOT NULL,                -- GeoJSON Polygon/MultiPolygon
    altitude_ceiling_m REAL,                        -- 禁飞高度上限 (NULL = 无限)
    effective_from    TEXT,                         -- 临时禁飞区生效时间
    effective_until   TEXT,                         -- 临时禁飞区失效时间
    issuing_authority TEXT,                         -- 发布机构
    description       TEXT,
    is_active         INTEGER NOT NULL DEFAULT 1,
    bbox_min_lat REAL, bbox_max_lat REAL,           -- 快速 bbox 预筛选
    bbox_min_lng REAL, bbox_max_lng REAL,
    metadata_json     TEXT DEFAULT '{}',
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_nfz_active ON no_fly_zones (is_active);


-- ---------------------------------------------------------------------------
-- 2.8 firmware_compatibility — 固件-载荷-算法兼容性矩阵
-- ---------------------------------------------------------------------------
-- 设计意图:
--   设备固件版本决定了它能搭载哪些载荷、运行哪些算法。
--   此表从 device.firmware_version 和 payload.model / algorithm.version
--   推导出兼容性约束。L2 PayloadCompatValidator 需要此表。
CREATE TABLE IF NOT EXISTS firmware_compatibility (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    device_model    TEXT NOT NULL,                -- "DJI-M300-RTK"
    firmware_min    TEXT NOT NULL,                -- "v04.00.0100" (最低兼容固件版本)
    firmware_max    TEXT,                         -- NULL = 无上限
    payload_model   TEXT,                         -- 兼容的载荷型号 (NULL = 不限制载荷)
    algorithm_id    TEXT,                         -- 兼容的算法 ID (NULL = 不限制算法)
    sensor_model    TEXT,                         -- 兼容的传感器型号
    notes           TEXT,
    is_active       INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_fw_compat
    ON firmware_compatibility (device_model, is_active);


-- ============================================================================
-- PART 3: 索引设计总结
-- ============================================================================
--
-- ┌────────────────────────────────────────────────────────────────────────┐
-- │ 3.1 SQLite MVP 索引策略                                                │
-- ├────────────────────────────────────────────────────────────────────────┤
-- │ 索引类型              │ 用途                        │ 覆盖表           │
-- ├────────────────────────┼─────────────────────────────┼──────────────────┤
-- │ PK (自动 B-Tree)       │ 精确匹配: WHERE id = ?      │ 所有实体表       │
-- │ status 列索引          │ L1 可用性过滤               │ 所有实体表       │
-- │ name 列索引            │ L1 名称精确匹配             │ 所有实体表       │
-- │ (entity_type, alias)   │ 模糊匹配预筛选              │ entity_aliases   │
-- │ (entity_type, entity_id)│ 嵌入向量加载               │ entity_embeddings│
-- │ (source_*) / (target_*)│ 实体关系遍历                │ entity_relationships│
-- │ is_active, layer       │ L2 规则筛选                 │ rules            │
-- │ timestamp_iso8601      │ 审计日志时间范围查询        │ audit_log        │
-- │ verdict                │ 审计日志按判决过滤          │ audit_log        │
-- │ (device_id, status,    │ 飞行计划冲突检测            │ flight_plans     │
-- │  scheduled_start, _end)│                             │                  │
-- │ is_active              │ 禁飞区过滤                  │ no_fly_zones     │
-- │ firmware_compatibility │ 固件兼容查询                │ firmware_comp    │
-- └────────────────────────┴─────────────────────────────┴──────────────────┘
--
-- ┌────────────────────────────────────────────────────────────────────────┐
-- │ 3.2 PostgreSQL + PostGIS + pgvector 索引增强                           │
-- ├────────────────────────────────────────────────────────────────────────┤
-- │ 索引类型               │ 用途                         │ 覆盖列          │
-- ├─────────────────────────┼──────────────────────────────┼─────────────────┤
-- │ GIN (jsonb_ops)         │ metadata_json 灵活查询       │ 所有实体表      │
-- │ GIN (array_ops)         │ 数组列 (兼容设备列表等)      │ JSONB 数组列    │
-- │ GiST (geometry)         │ 空间查询 (ST_Intersects 等)  │ boundary_geom   │
-- │ pg_trgm GIN (name, desc)│ 模糊匹配 (替代 Levenshtein)  │ name, desc      │
-- │ pgvector IVFFlat/HNSW   │ ANN 语义搜索                  │ embedding       │
-- │ BRIN (created_at)       │ 大表时间范围查询              │ created_at      │
-- │ Partial Index           │ 按 status 部分索引            │ WHERE active=1  │
-- └─────────────────────────┴──────────────────────────────┴─────────────────┘


-- ============================================================================
-- PART 4: MVP (SQLite) 完整 DDL — 可直接执行
-- ============================================================================
-- 以下为 SQLite 兼容的建表语句汇总。上面 PART 0-2 的 CREATE TABLE 语句
-- 已经按 SQLite 语法编写，此处仅补充额外的 MVP 阶段索引（部分索引已在各表
-- 定义中随 CREATE TABLE 一同创建）。

-- 4.1 实体表 status 索引 (每个实体表)
CREATE INDEX IF NOT EXISTS idx_device_status ON device (status);
CREATE INDEX IF NOT EXISTS idx_device_name   ON device (name);
CREATE INDEX IF NOT EXISTS idx_route_status  ON route (status);
CREATE INDEX IF NOT EXISTS idx_route_name    ON route (name);
CREATE INDEX IF NOT EXISTS idx_zone_status   ON mission_zone (status);
CREATE INDEX IF NOT EXISTS idx_zone_name     ON mission_zone (name);
CREATE INDEX IF NOT EXISTS idx_airport_status ON airport (status);
CREATE INDEX IF NOT EXISTS idx_airport_name  ON airport (name);
CREATE INDEX IF NOT EXISTS idx_personnel_status ON personnel (status);
CREATE INDEX IF NOT EXISTS idx_personnel_name ON personnel (name);
CREATE INDEX IF NOT EXISTS idx_sensor_status ON sensor (status);
CREATE INDEX IF NOT EXISTS idx_sensor_name   ON sensor (name);
CREATE INDEX IF NOT EXISTS idx_payload_status ON payload (status);
CREATE INDEX IF NOT EXISTS idx_payload_name  ON payload (name);
CREATE INDEX IF NOT EXISTS idx_algorithm_status ON algorithm (status);
CREATE INDEX IF NOT EXISTS idx_algorithm_name ON algorithm (name);
CREATE INDEX IF NOT EXISTS idx_task_status   ON task (status);
CREATE INDEX IF NOT EXISTS idx_task_name     ON task (name);

-- 4.2 模糊匹配加速 (前缀搜索)
CREATE INDEX IF NOT EXISTS idx_aliases_prefix
    ON entity_aliases (entity_type, alias COLLATE NOCASE);

-- 4.3 飞行计划冲突检测 (时间重叠)
-- SQLite 不支持 EXCLUDE 约束，冲突检测逻辑在 Python 层实现
CREATE INDEX IF NOT EXISTS idx_fp_device_active
    ON flight_plans (device_id, status)
    WHERE status IN ('planned', 'approved', 'active');

-- 4.4 实体关系复合索引
CREATE INDEX IF NOT EXISTS idx_rel_device_payload
    ON entity_relationships (source_entity_type, source_entity_id, relationship_type)
    WHERE relationship_type = 'carries' AND is_current = 1;


-- ============================================================================
-- PART 5: PostgreSQL + PostGIS + pgvector 迁移 DDL
-- ============================================================================
--
-- 迁移路径概述:
--   SQLite → PostgreSQL 的数据迁移用 pgloader 或自定义 Python 脚本。
--   以下列出每种表结构的变更内容。
--
-- ┌──────────────────────────────────────────────────────────────────────────┐
-- │ 5.1 全局变更                                                             │
-- ├──────────────────────────────────────────────────────────────────────────┤
-- │ SQLite                            │ PostgreSQL                           │
-- ├────────────────────────────────────┼──────────────────────────────────────┤
-- │ TEXT PRIMARY KEY                  │ TEXT PRIMARY KEY (不变)               │
-- │ TEXT DEFAULT '{}'                 │ JSONB DEFAULT '{}'::jsonb             │
-- │ TEXT DEFAULT '[]'                 │ JSONB DEFAULT '[]'::jsonb             │
-- │ INTEGER NOT NULL DEFAULT 0 (bool) │ BOOLEAN NOT NULL DEFAULT false        │
-- │ TEXT (日期时间)                    │ TIMESTAMPTZ NOT NULL DEFAULT now()    │
-- │ CHECK (col IN (...))              │ 创建枚举类型或保留 CHECK               │
-- │ REAL                              │ DOUBLE PRECISION 或 NUMERIC           │
-- └────────────────────────────────────┴──────────────────────────────────────┘
--
-- 推荐: 为核心枚举创建自定义类型
--   CREATE TYPE entity_status AS ENUM ('active', 'inactive', 'maintenance', 'retired', 'offline', 'suspended', 'restricted', 'deprecated', 'calibration', 'repair');
--   CREATE TYPE failure_mode_type AS ENUM ('HARD_FAIL', 'SOFT_FAIL', 'RETRY', 'SILENT_FAIL');
--
-- ┌──────────────────────────────────────────────────────────────────────────┐
-- │ 5.2 各表具体变更                                                          │
-- ├──────────────────────────────────────────────────────────────────────────┤
-- │ 所有实体表:                                                               │
-- │   + ADD COLUMN embedding VECTOR(1024)                                    │
-- │     -- BGE-M3 嵌入向量; 替代 entity_embeddings 表的 embedding_json       │
-- │   + 可以 DROP entity_embeddings 表 (嵌入向量直接存在实体表里)             │
-- │                                                                          │
-- │ device:                                                                  │
-- │   compatible_devices_json → 删除此列 (用 entity_relationships 替代)       │
-- │                                                                          │
-- │ route:                                                                   │
-- │   bbox_min_lat/bbox_max_lat/bbox_min_lng/bbox_max_lng → 用 geometry 替代 │
-- │   + ADD COLUMN route_geom GEOMETRY(LINESTRING, 4326)                    │
-- │   + ADD COLUMN bbox_geom GEOMETRY(POLYGON, 4326)                        │
-- │                                                                          │
-- │ mission_zone:                                                            │
-- │   boundary_json → boundary_geom GEOMETRY(POLYGON/MULTIPOLYGON, 4326)    │
-- │   bbox_* 列 → bbox_geom GEOMETRY(POLYGON, 4326)                         │
-- │   no_fly_subzones_json → 移至 no_fly_zones 表 (FK: mission_zone_id)      │
-- │                                                                          │
-- │ airport:                                                                 │
-- │   latitude/longitude → location_geom GEOMETRY(POINT, 4326)              │
-- │                                                                          │
-- │ no_fly_zones:                                                            │
-- │   boundary_json → boundary_geom GEOMETRY(POLYGON/MULTIPOLYGON, 4326)    │
-- │                                                                          │
-- │ flight_plans:                                                            │
-- │   bounding_box_json → bbox_geom GEOMETRY(POLYGON, 4326)                 │
-- │   + 添加 EXCLUDE 约束 (见下方 5.3)                                       │
-- │                                                                          │
-- │ entity_embeddings:                                                       │
-- │   embedding_json TEXT → embedding VECTOR(1024)                           │
-- │   或: 删除此表，在每个实体表添加 embedding VECTOR(1024) 列               │
-- └──────────────────────────────────────────────────────────────────────────┘
--
-- ┌──────────────────────────────────────────────────────────────────────────┐
-- │ 5.3 PostgreSQL 空间索引与约束 (PostGIS 扩展)                              │
-- ├──────────────────────────────────────────────────────────────────────────┤
-- │ -- 启用扩展                                                              │
-- │ CREATE EXTENSION IF NOT EXISTS postgis;                                  │
-- │ CREATE EXTENSION IF NOT EXISTS pg_trgm;                                  │
-- │ CREATE EXTENSION IF NOT EXISTS vector;  -- pgvector                      │
-- │                                                                          │
-- │ -- route 空间索引                                                        │
-- │ CREATE INDEX idx_route_geom ON route USING GIST (route_geom);           │
-- │ CREATE INDEX idx_route_bbox ON route USING GIST (bbox_geom);            │
-- │                                                                          │
-- │ -- mission_zone 空间索引                                                 │
-- │ CREATE INDEX idx_zone_geom ON mission_zone USING GIST (boundary_geom);  │
-- │                                                                          │
-- │ -- airport 空间索引                                                      │
-- │ CREATE INDEX idx_airport_geom ON airport USING GIST (location_geom);    │
-- │                                                                          │
-- │ -- no_fly_zones 空间索引                                                 │
-- │ CREATE INDEX idx_nfz_geom ON no_fly_zones USING GIST (boundary_geom);   │
-- │                                                                          │
-- │ -- flight_plans 空间索引                                                 │
-- │ CREATE INDEX idx_fp_bbox ON flight_plans USING GIST (bbox_geom);        │
-- │                                                                          │
-- │ -- 时间+空间排他约束 (防止同一设备在同一时间有两项飞行计划)               │
-- │ ALTER TABLE flight_plans ADD CONSTRAINT exclude_device_time             │
-- │   EXCLUDE USING GIST (                                                    │
-- │     device_id WITH =,                                                    │
-- │     tstzrange(scheduled_start, scheduled_end) WITH &&                    │
-- │   ) WHERE (status IN ('planned', 'approved', 'active'));                │
-- └──────────────────────────────────────────────────────────────────────────┘
--
-- ┌──────────────────────────────────────────────────────────────────────────┐
-- │ 5.4 pgvector 索引 (语义匹配)                                              │
-- ├──────────────────────────────────────────────────────────────────────────┤
-- │ -- 每个实体表的 embedding 列                                              │
-- │ -- IVFFlat: 适合静态/准静态数据，构建快，召回率稍低                        │
-- │ CREATE INDEX idx_device_embedding ON device                                │
-- │   USING ivfflat (embedding vector_cosine_ops)                              │
-- │   WITH (lists = 10);  -- lists ≈ sqrt(行数)，100-300 行用 10-17          │
-- │                                                                            │
-- │ -- HNSW: 适合动态数据，构建慢，召回率更高，查询更快                        │
-- │ CREATE INDEX idx_device_embedding_hnsw ON device                           │
-- │   USING hnsw (embedding vector_cosine_ops)                                 │
-- │   WITH (m = 16, ef_construction = 64);                                    │
-- │                                                                            │
-- │ 查询示例:                                                                  │
-- │   SELECT id, name,                                                        │
-- │          1 - (embedding <=> $query_embedding) AS similarity               │
-- │   FROM device                                                             │
-- │   ORDER BY embedding <=> $query_embedding                                 │
-- │   LIMIT 5;                                                                │
-- └──────────────────────────────────────────────────────────────────────────┘
--
-- ┌──────────────────────────────────────────────────────────────────────────┐
-- │ 5.5 pg_trgm 索引 (模糊匹配 — 替代 Python Levenshtein)                     │
-- ├──────────────────────────────────────────────────────────────────────────┤
-- │ CREATE INDEX idx_device_name_trgm ON device USING GIN (name gin_trgm_ops);│
-- │ CREATE INDEX idx_device_desc_trgm ON device USING GIN (description gin_trgm_ops);│
-- │ CREATE INDEX idx_route_name_trgm ON route USING GIN (name gin_trgm_ops); │
-- │ -- ... 为每个实体表的 name 和 description 添加                            │
-- │                                                                            │
-- │ 查询示例:                                                                  │
-- │   SELECT id, name, similarity(name, 'M300') AS sim                        │
-- │   FROM device                                                             │
-- │   WHERE name % 'M300'  -- % = pg_trgm 相似度操作符                        │
-- │   ORDER BY sim DESC                                                       │
-- │   LIMIT 5;                                                                │
-- └──────────────────────────────────────────────────────────────────────────┘
--
-- ┌──────────────────────────────────────────────────────────────────────────┐
-- │ 5.6 BRIN 索引 (大表时间范围查询 — 适用于 audit_log)                       │
-- ├──────────────────────────────────────────────────────────────────────────┤
-- │ CREATE INDEX idx_audit_created_brin ON audit_log                          │
-- │   USING BRIN (created_at) WITH (pages_per_range = 32);                   │
-- └──────────────────────────────────────────────────────────────────────────┘


-- ============================================================================
-- PART 6: 嵌入向量存储方案
-- ============================================================================
--
-- ┌────────────────────────────────────────────────────────────────────┐
-- │ 方案对比                                                            │
-- ├──────────────┬─────────────────────────┬───────────────────────────┤
-- │ 阶段         │ 存储                     │ 检索                      │
-- ├──────────────┼─────────────────────────┼───────────────────────────┤
-- │ MVP (SQLite) │ entity_embeddings 表     │ FAISS 内存 IndexFlatIP    │
-- │              │ embedding_json 列 (TEXT) │ 启动时全量加载到 FAISS    │
-- │              │ 或独立 .npy / .json 文件 │ 校验时在 FAISS 中 ANN     │
│ ├──────────────┼─────────────────────────┼───────────────────────────┤
-- │ 完整版 (PG)  │ 实体表 embedding 列      │ pgvector IVFFlat / HNSW   │
-- │              │ vector(1024)             │ SQL 近邻查询              │
-- └──────────────┴─────────────────────────┴───────────────────────────┘
--
-- MVP FAISS 方案详解:
--   1. 嵌入计算 (离线): 遍历所有实体的 source_text，调用 BGE-M3 生
--      成 1024 维向量，存入 entity_embeddings.embedding_json
--   2. 启动加载: KBFacade._init_faiss() 读取嵌入表，构建
--      faiss.IndexFlatIP(1024) 或 faiss.IndexHNSWFlat(1024, 32)
--   3. 校验时查询: L1 语义匹配时，将查询文本转为向量，FAISS.search(query_vec, k=5)
--      返回 top-5 候选 entity_id
--   4. 候选重排序: 取出候选实体完整信息 → 规则引擎做进一步过滤
--
-- 备选: 如果 FAISS 依赖引入困难，可降级为纯 JSON 文件方案:
--   启动时从 entity_embeddings 表读取全量 JSON 向量 → 用 numpy 做
--   cosine_similarity(query_vec, matrix) → argsort → top-k
--   (100-300 条实体 × 1024 维 = ~1-3MB，numpy 内存计算 < 1ms)
--
-- 索引生命周期:
--   1. INSERT / UPDATE 实体时: 重新计算 source_text 嵌入
--   2. MVP: 手动触发 FAISS 索引重建 (重启服务)
--   3. 完整版: INSERT/UPDATE 触发器 → 后台任务计算嵌入 → 更新 pgvector 索引


-- ============================================================================
-- PART 7: 示例种子数据
-- ============================================================================

-- KB 版本记录
INSERT INTO kb_version (version_tag, description, entity_counts) VALUES (
    'kb20260724.1',
    'MVP 种子数据 — 4 设备 + 3 航线 + 2 区域 + 2 起降点 + 3 人员 + 2 传感器 + 2 载荷 + 1 算法',
    '{"DEVICE":4, "ROUTE":3, "MISSION_ZONE":2, "AIRPORT":2, "PERSONNEL":3, "SENSOR":2, "PAYLOAD":2, "ALGORITHM":1, "TASK":0}'
);

-- 设备 (对齐现有 chat_and_query 硬编码数据)
INSERT INTO device (id, name, model, serial_number, status,
    max_range_m, max_endurance_s, max_speed_ms, max_altitude_m, max_payload_kg,
    battery_capacity_wh, rth_margin_percent, rtk_capable, bvlos_capable,
    communication_type, max_control_distance_m, firmware_version,
    home_airport_id, description)
VALUES
('UAV-001', 'DJI M300 RTK #1', 'DJI-M300-RTK', 'SN-M300-001', 'active',
 15000.0, 3300.0, 23.0, 500.0, 2.7,
 274.0, 25.0, 1, 1,
 '4G', 8000.0, 'v04.00.0100',
 'AP-001',
 '大疆经纬 M300 RTK 旗舰级行业无人机，最大航程 15km，续航 55 分钟，支持 RTK 厘米级定位和超视距飞行，搭载 H20T 四合一云台，抗风等级 12m/s'),
('UAV-002', 'DJI M300 RTK #2', 'DJI-M300-RTK', 'SN-M300-002', 'active',
 15000.0, 3300.0, 23.0, 500.0, 2.7,
 274.0, 25.0, 1, 1,
 '4G', 8000.0, 'v04.00.0100',
 'AP-001',
 '大疆经纬 M300 RTK 二号机，配置与 #1 相同，常驻东部基地'),
('UAV-005', 'DJI Mavic 3E #1', 'DJI-Mavic3E', 'SN-M3E-001', 'maintenance',
 8000.0, 2700.0, 21.0, 500.0, 0.5,
 77.0, 25.0, 0, 0,
 'RF', 5000.0, 'v02.00.0300',
 'AP-002',
 '大疆 Mavic 3 Enterprise 小型行业机，航程 8km，便携式，不支持 RTK，目前维修中'),
('UAV-008', 'DJI Mavic 3E #2', 'DJI-Mavic3E', 'SN-M3E-008', 'active',
 8000.0, 2700.0, 21.0, 500.0, 0.5,
 77.0, 25.0, 0, 0,
 'RF', 5000.0, 'v02.00.0300',
 'AP-002',
 '大疆 Mavic 3 Enterprise 备用机，便携式电力巡检设备');

-- 航线
INSERT INTO route (id, name, status,
    total_distance_m, estimated_duration_s, max_altitude_m, min_altitude_m,
    departure_airport_id, arrival_airport_id,
    waypoints_json,
    bbox_min_lat, bbox_max_lat, bbox_min_lng, bbox_max_lng,
    difficulty_level, requires_rtk, requires_bvlos, mission_zone_id,
    description)
VALUES
('ROUTE-R3', 'R-3 东部海岸电力走廊巡检航线', 'active',
 8200.0, 1800.0, 120.0, 30.0,
 'AP-001', 'AP-001',
 '[{"order":1,"lat":31.2304,"lng":121.4737,"alt_m":100,"action":"hover"},
   {"order":2,"lat":31.2350,"lng":121.4800,"alt_m":100,"action":"photo"},
   {"order":3,"lat":31.2400,"lng":121.4850,"alt_m":100,"action":"photo"},
   {"order":4,"lat":31.2450,"lng":121.4900,"alt_m":100,"action":"hover"}]',
 31.2304, 31.2450, 121.4737, 121.4900,
 'medium', 1, 0, 'ZONE-01',
 '东部海岸电力走廊 A 段巡检航线，途经 4 个关键杆塔，总长 8.2km，需 RTK 定位'),
('ROUTE-R7', 'R-7 南部山区管线巡检航线', 'active',
 5200.0, 1500.0, 200.0, 50.0,
 'AP-001', 'AP-001',
 '[{"order":1,"lat":31.2100,"lng":121.4500,"alt_m":150,"action":"hover"},
   {"order":2,"lat":31.2150,"lng":121.4450,"alt_m":180,"action":"photo"},
   {"order":3,"lat":31.2200,"lng":121.4400,"alt_m":200,"action":"hover"}]',
 31.2100, 31.2200, 121.4400, 121.4500,
 'hard', 1, 1, 'ZONE-02',
 '南部山区天然气管线巡检航线，地形复杂需 BVLOS 飞行，高差大'),
('ROUTE-R12', 'R-12 变电站日常巡检航线', 'active',
 1500.0, 600.0, 50.0, 10.0,
 'AP-002', 'AP-002',
 '[{"order":1,"lat":31.2500,"lng":121.5000,"alt_m":30,"action":"hover"},
   {"order":2,"lat":31.2510,"lng":121.5020,"alt_m":40,"action":"photo"},
   {"order":3,"lat":31.2520,"lng":121.5030,"alt_m":40,"action":"hover"}]',
 31.2500, 31.2520, 121.5000, 121.5030,
 'easy', 0, 0, NULL,
 '变电站短距离日常巡检航线，适合 Mavic 3E 等小型设备');

-- 巡检区域
INSERT INTO mission_zone (id, name, status, area_type, area_sqm,
    boundary_json,
    bbox_min_lat, bbox_max_lat, bbox_min_lng, bbox_max_lng,
    altitude_min_m, altitude_max_m, risk_level, communication_coverage,
    requires_rtk, requires_bvlos, nearest_airport_id,
    description)
VALUES
('ZONE-01', '东部海岸电力走廊 A 段', 'active', 'powerline', 2500000.0,
 '[{"type":"Polygon","coordinates":[[[121.470,31.228],[121.492,31.228],[121.492,31.248],[121.470,31.248],[121.470,31.228]]]}]',
 31.228, 31.248, 121.470, 121.492,
 20.0, 150.0, 'medium', 'partial', 1, 0, 'AP-001',
 '东部沿海 220kV 高压输电线路走廊，含 12 基杆塔，部分区域 4G 信号弱'),
('ZONE-02', '南部山区天然气管线 B 段', 'active', 'pipeline', 1800000.0,
 '[{"type":"Polygon","coordinates":[[[121.435,31.205],[121.455,31.205],[121.455,31.225],[121.435,31.225],[121.435,31.205]]]}]',
 31.205, 31.225, 121.435, 121.455,
 30.0, 250.0, 'high', 'partial', 1, 1, 'AP-001',
 '南部山区高压天然气管线，地形起伏大，需 BVLOS 操作，含 3 处通信盲区');

-- 起降点
INSERT INTO airport (id, name, status,
    latitude, longitude, altitude_m,
    airport_type, max_concurrent_drones, supported_models_json,
    has_rtk_base_station, has_charging_station, has_weather_station,
    has_4g_coverage, has_5g_coverage,
    description)
VALUES
('AP-001', '东部基地 1 号起降点', 'active',
 31.2304, 121.4737, 15.0,
 'fixed', 3, '["DJI-M300-RTK","DJI-Mavic3E"]',
 1, 1, 1, 1, 0,
 '东部基地主起降点，配备 RTK 基站和充电站，支持 3 台无人机同时起降'),
('AP-002', '东部基地 2 号起降点 (移动)', 'active',
 31.2500, 121.5000, 10.0,
 'portable', 1, '["DJI-Mavic3E"]',
 0, 0, 0, 1, 0,
 '移动式起降平台，部署在变电站附近，仅支持小型设备');

-- 人员
INSERT INTO personnel (id, name, status,
    role, license_level,
    certifications_json, device_certifications_json,
    max_concurrent_drones, contact_phone,
    description)
VALUES
('P-001', '张伟', 'active', 'pilot', 'certified',
 '[{"type":"CAAC_UAV_PILOT","level":"III","expiry":"2027-03-15"},
   {"type":"NIGHT_FLIGHT","expiry":"2026-12-31"},
   {"type":"BVLOS","expiry":"2027-01-20"}]',
 '["DJI-M300-RTK","DJI-Mavic3E"]',
 2, '13800001001',
 '主任飞手，持 CAAC III 级证书，具备 BVLOS 和夜间飞行资质'),
('P-002', '李芳', 'active', 'observer', 'certified',
 '[{"type":"CAAC_UAV_PILOT","level":"II","expiry":"2027-06-01"}]',
 '["DJI-Mavic3E"]',
 1, '13800001002',
 '观察员兼备用飞手，主要操作小型设备'),
('P-003', '王强', 'inactive', 'pilot', 'certified',
 '[{"type":"CAAC_UAV_PILOT","level":"III","expiry":"2026-01-01"}]',
 '["DJI-M300-RTK"]',
 1, '13800001003',
 '飞手，证书已过期，当前请假中');

-- 传感器
INSERT INTO sensor (id, name, status, sensor_type, model,
    compatible_devices_json, compatible_payloads_json,
    resolution, frame_rate, focal_length_mm, field_of_view_deg,
    weight_g, power_consumption_w, max_operating_distance_m,
    description)
VALUES
('S-001', 'H20T 热成像传感器', 'active', 'thermal_ir', 'DJI-H20T-IR',
 '["DJI-M300-RTK"]', '["PLD-001"]',
 '640x512', 30.0, 13.5, 45.0,
 280.0, 8.0, 2000.0,
 '大疆 H20T 热成像模组，640x512 分辨率，30Hz，支持 -40 到 550 度测温范围'),
('S-002', 'H20T 可见光传感器', 'active', 'visible_rgb', 'DJI-H20T-RGB',
 '["DJI-M300-RTK"]', '["PLD-001"]',
 '1920x1080', 30.0, 6.8, 82.0,
 200.0, 5.0, 3000.0,
 '大疆 H20T 可见光模组，20MP，1/1.7" CMOS，支持 200x 混合变焦');

-- 载荷
INSERT INTO payload (id, name, status, payload_type, model,
    weight_kg, dimensions_mm_json,
    compatible_devices_json, required_sensor_ids_json,
    power_consumption_w,
    description)
VALUES
('PLD-001', 'H20T 四合一云台载荷', 'active', 'gimbal', 'DJI-H20T',
 0.68, '{"length":150,"width":120,"height":180}',
 '["DJI-M300-RTK"]', '["S-001","S-002"]',
 15.0,
 '大疆禅思 H20T 四合一云台相机，集成 20MP 变焦 + 12MP 广角 + 热成像 + 激光测距'),
('PLD-002', '第三方气体检测载荷', 'active', 'gas_detector', 'GD-1000',
 0.45, '{"length":100,"width":80,"height":120}',
 '["DJI-M300-RTK","DJI-Mavic3E"]', '[]',
 5.0,
 '甲烷/硫化氢气体检测模组，适用于天然气管线巡检');

-- 算法
INSERT INTO algorithm (id, name, status, algorithm_type, model_architecture, version,
    required_sensor_types_json, min_resolution,
    compatible_hardware_json, inference_time_ms, accuracy,
    description)
VALUES
('ALG-001', '绝缘子缺陷检测 v2', 'active', 'object_detection', 'YOLOv8-L', '2.1.0',
 '["visible_rgb"]', '1280x720',
 '["GPU-NVIDIA-A100","GPU-NVIDIA-Orin","GPU-NVIDIA-RTX4090"]',
 45.0, 0.87,
 '基于 YOLOv8-L 的绝缘子自爆/破损/闪络缺陷检测模型，mAP@0.5=0.87');

-- 别名
INSERT INTO entity_aliases (entity_type, entity_id, alias, alias_type) VALUES
-- 设备别名
('DEVICE', 'UAV-001', 'M300-1', 'abbreviation'),
('DEVICE', 'UAV-001', '一号机', 'common'),
('DEVICE', 'UAV-001', 'DJI-M300-01', 'code'),
('DEVICE', 'UAV-002', 'M300-2', 'abbreviation'),
('DEVICE', 'UAV-002', '二号机', 'common'),
('DEVICE', 'UAV-005', 'M3E-1', 'abbreviation'),
('DEVICE', 'UAV-005', '五号机', 'common'),
('DEVICE', 'UAV-008', 'M3E-2', 'abbreviation'),
('DEVICE', 'UAV-008', '八号机', 'common'),
-- 航线别名
('ROUTE', 'ROUTE-R3', 'R3', 'code'),
('ROUTE', 'ROUTE-R3', 'R-3', 'code'),
('ROUTE', 'ROUTE-R3', '东部海岸线', 'common'),
('ROUTE', 'ROUTE-R3', '电力走廊巡检', 'common'),
('ROUTE', 'ROUTE-R7', 'R7', 'code'),
('ROUTE', 'ROUTE-R7', 'R-7', 'code'),
('ROUTE', 'ROUTE-R7', '南部山区', 'common'),
('ROUTE', 'ROUTE-R7', '管线巡检', 'common'),
('ROUTE', 'ROUTE-R12', 'R12', 'code'),
('ROUTE', 'ROUTE-R12', '变电站巡检', 'common'),
-- 区域别名
('MISSION_ZONE', 'ZONE-01', '东部走廊', 'common'),
('MISSION_ZONE', 'ZONE-01', '电力走廊A段', 'common'),
('MISSION_ZONE', 'ZONE-02', '南部管线', 'common'),
-- 起降点别名
('AIRPORT', 'AP-001', '东部基地', 'common'),
('AIRPORT', 'AP-001', '1号起降点', 'common'),
('AIRPORT', 'AP-002', '移动起降点', 'common');

-- 实体关系
INSERT INTO entity_relationships (source_entity_type, source_entity_id, relationship_type,
    target_entity_type, target_entity_id, is_current)
VALUES
-- 设备搭载载荷
('DEVICE', 'UAV-001', 'carries', 'PAYLOAD', 'PLD-001', 1),
('DEVICE', 'UAV-002', 'carries', 'PAYLOAD', 'PLD-002', 1),
-- 载荷安装传感器
('PAYLOAD', 'PLD-001', 'mounts', 'SENSOR', 'S-001', 1),
('PAYLOAD', 'PLD-001', 'mounts', 'SENSOR', 'S-002', 1),
-- 航线位于区域
('ROUTE', 'ROUTE-R3', 'located_in', 'MISSION_ZONE', 'ZONE-01', 1),
('ROUTE', 'ROUTE-R7', 'located_in', 'MISSION_ZONE', 'ZONE-02', 1),
-- 设备常驻起降点
('DEVICE', 'UAV-001', 'based_at', 'AIRPORT', 'AP-001', 1),
('DEVICE', 'UAV-002', 'based_at', 'AIRPORT', 'AP-001', 1),
('DEVICE', 'UAV-005', 'based_at', 'AIRPORT', 'AP-002', 1),
('DEVICE', 'UAV-008', 'based_at', 'AIRPORT', 'AP-002', 1),
-- 人员认证设备
('PERSONNEL', 'P-001', 'certified_for', 'DEVICE', 'UAV-001', 1),
('PERSONNEL', 'P-001', 'certified_for', 'DEVICE', 'UAV-002', 1),
('PERSONNEL', 'P-001', 'certified_for', 'DEVICE', 'UAV-008', 1),
('PERSONNEL', 'P-002', 'certified_for', 'DEVICE', 'UAV-008', 1),
-- 算法依赖传感器
('ALGORITHM', 'ALG-001', 'depends_on', 'SENSOR', 'S-002', 1);

-- L2 核心规则
INSERT INTO rules (rule_id, name, description, layer, category,
    failure_mode, severity,
    involved_entity_types_json,
    condition_template, evidence_template,
    is_active, priority, timeout_ms, requires_spatial)
VALUES
-- HARD 约束(6条)
('H-001', 'device_available',
 '设备必须处于 active 状态',
 'L2', 'capability', 'HARD_FAIL', 'BLOCKER',
 '["DEVICE"]',
 'device.status == "active"',
 '设备 {device_id} 当前状态为 {device_status}，不可派遣',
 1, 10, 10, 0),

('H-002', 'device_range_sufficient',
 '设备最大航程必须大于等于航线总距离（含 RTH 安全裕度）',
 'L2', 'capability', 'HARD_FAIL', 'BLOCKER',
 '["DEVICE", "ROUTE"]',
 'device.max_range_m >= route.total_distance_m * (1 + device.rth_margin_percent / 100.0)',
 '设备 {device_id} 最大航程 {device_max_range_m}m 不足覆盖航线 {route_id} 总距离 {route_total_distance_m}m（含 {rth_margin}% RTH 裕度需 {required_range_m}m）',
 1, 20, 20, 0),

('H-003', 'battery_sufficient',
 '设备电量须满足任务消耗 + RTH 裕度 + 安全底量',
 'L2', 'capability', 'HARD_FAIL', 'BLOCKER',
 '["DEVICE", "ROUTE"]',
 'device.battery_capacity_wh * (1 - device.rth_margin_percent/100.0 - device.min_operating_battery_percent/100.0) >= route.estimated_duration_s * payload.power_consumption_w / 3600.0',
 '设备 {device_id} 电池容量不足以完成航线 {route_id}（最低电量要求 {required_wh}Wh，当前可用 {available_wh}Wh）',
 1, 30, 20, 0),

('H-004', 'payload_weight_compatible',
 '载荷重量必须在设备最大载荷范围内',
 'L2', 'compatibility', 'HARD_FAIL', 'BLOCKER',
 '["DEVICE", "PAYLOAD"]',
 'payload.weight_kg <= device.max_payload_kg',
 '载荷 {payload_id} 重量 {payload_weight_kg}kg 超出设备 {device_id} 最大载荷 {device_max_payload_kg}kg',
 1, 40, 10, 0),

('H-005', 'no_fly_zone_violation',
 '航线不得进入禁飞区',
 'L2', 'spatial', 'HARD_FAIL', 'BLOCKER',
 '["ROUTE"]',
 'NOT any(nfz.intersects(route.waypoints))',
 '航线 {route_id} 穿越禁飞区 {nfz_id}: {nfz_name}',
 1, 50, 50, 1),

('H-006', 'bvlos_requirement_met',
 'BVLOS 航线需要 BVLOS 能力的设备',
 'L2', 'safety', 'HARD_FAIL', 'BLOCKER',
 '["DEVICE", "ROUTE"]',
 'NOT route.requires_bvlos OR device.bvlos_capable',
 '航线 {route_id} 要求 BVLOS 超视距飞行，但设备 {device_id} 不具备 BVLOS 能力',
 1, 60, 10, 0),

-- SOFT 约束(4条)
('S-001', 'firmware_version_check',
 '固件版本检查（过期不阻断，发警告）',
 'L2', 'compatibility', 'SOFT_FAIL', 'WARNING',
 '["DEVICE"]',
 'device.firmware_version >= firmware_compatibility.firmware_min',
 '设备 {device_id} 固件版本 {fw_version} 低于推荐版本 {recommended_version}',
 1, 100, 10, 0),

('S-002', 'sensor_calibration_check',
 '传感器校准有效期检查',
 'L2', 'compatibility', 'SOFT_FAIL', 'WARNING',
 '["SENSOR"]',
 'sensor.status != "calibration"',
 '传感器 {sensor_id} 正在校准中，检测结果可能不准确',
 1, 110, 10, 0),

('S-003', 'personnel_certification_expiry',
 '人员资质过期检查',
 'L2', 'regulatory', 'SOFT_FAIL', 'WARNING',
 '["PERSONNEL"]',
 'ALL(personnel.certifications, cert.expiry > today)',
 '人员 {personnel_id} 资质 {cert_type} 已于 {expiry_date} 过期',
 1, 120, 10, 0),

('S-004', 'device_maintenance_due',
 '设备维护周期提醒',
 'L2', 'capability', 'SOFT_FAIL', 'WARNING',
 '["DEVICE"]',
 'device.status != "maintenance"',
 '设备 {device_id} 正在维修中，建议更换设备',
 1, 130, 10, 0),

-- CROSS 跨参数约束(4条)
('C-001', 'personnel_device_certified',
 '人员须持有指定设备的操作认证',
 'L2', 'regulatory', 'HARD_FAIL', 'BLOCKER',
 '["PERSONNEL", "DEVICE"]',
 'device.model IN personnel.device_certifications',
 '人员 {personnel_id} 未持有设备型号 {device_model} 的操作认证',
 1, 200, 20, 0),

('C-002', 'payload_sensor_requirement_met',
 '载荷所需的传感器须全部安装',
 'L2', 'compatibility', 'HARD_FAIL', 'BLOCKER',
 '["PAYLOAD", "SENSOR"]',
 'ALL(payload.required_sensor_ids, sensor_id IN active_sensors)',
 '载荷 {payload_id} 需要传感器 {sensor_id}，但该传感器未安装或不可用',
 1, 210, 20, 0),

('C-003', 'algorithm_sensor_match',
 '算法所需的传感器类型与实际安装传感器匹配',
 'L2', 'compatibility', 'HARD_FAIL', 'BLOCKER',
 '["ALGORITHM", "SENSOR"]',
 'ALL(algorithm.required_sensor_types, type IN active_sensor_types)',
 '算法 {algorithm_id} 需要传感器类型 {sensor_type}，但未检测到已安装的该类型传感器',
 1, 220, 20, 0),

('C-004', 'personnel_concurrent_limit',
 '人员同时操控的无人机数量不超过上限',
 'L2', 'safety', 'HARD_FAIL', 'BLOCKER',
 '["PERSONNEL", "DEVICE"]',
 'personnel.active_task_count < personnel.max_concurrent_drones',
 '人员 {personnel_id} 当前已操控 {active_count} 台无人机，达到上限 {max_count} 台',
 1, 230, 20, 0),

-- GEO 空间约束(1条，已包含在 H-005 中；此处为 BVLOS 地理检查)
('G-001', 'bvlos_geo_check',
 'BVLOS 航线区域通信覆盖检查',
 'L2', 'spatial', 'SOFT_FAIL', 'WARNING',
 '["ROUTE", "MISSION_ZONE"]',
 'NOT route.requires_bvlos OR mission_zone.communication_coverage != "none"',
 'BVLOS 航线 {route_id} 所在区域 {zone_id} 通信覆盖不足（{coverage}），存在失控风险',
 1, 300, 50, 1);

-- 禁飞区
INSERT INTO no_fly_zones (zone_id, name, zone_type, boundary_json,
    altitude_ceiling_m, issuing_authority, description, is_active,
    bbox_min_lat, bbox_max_lat, bbox_min_lng, bbox_max_lng)
VALUES
('NFZ-001', '军事禁区 A-12', 'permanent',
 '{"type":"Polygon","coordinates":[[[121.478,31.238],[121.486,31.238],[121.486,31.246],[121.478,31.246],[121.478,31.238]]]}',
 NULL, '东部战区空军',
 '永久军事禁飞区，禁止一切民用无人机进入。ROUTE-R3 的 WP3 (121.485,31.240) 明确位于禁飞区内，WP2->WP3 线段穿越禁飞区。',
 1, 31.238, 31.246, 121.478, 121.486),
('NFZ-002', '机场净空保护区', 'permanent',
 '{"type":"Polygon","coordinates":[[[121.500,31.260],[121.520,31.260],[121.520,31.280],[121.500,31.280],[121.500,31.260]]]}',
 120.0, '民航华东管理局',
 '上海浦东国际机场净空保护区，限高 120m',
 1, 31.260, 31.280, 121.500, 121.520);

-- 固件兼容性
INSERT INTO firmware_compatibility (device_model, firmware_min, firmware_max,
    payload_model, algorithm_id, sensor_model, notes)
VALUES
('DJI-M300-RTK', 'v04.00.0000', NULL, 'DJI-H20T', NULL, 'DJI-H20T-IR', 'H20T 完整支持'),
('DJI-M300-RTK', 'v04.00.0000', NULL, 'DJI-H20T', NULL, 'DJI-H20T-RGB', 'H20T 完整支持'),
('DJI-M300-RTK', 'v04.00.0000', NULL, 'GD-1000', NULL, NULL, '第三方气体检测载荷需 SkyPort V2'),
('DJI-Mavic3E', 'v02.00.0000', NULL, 'GD-1000', NULL, NULL, '仅支持轻型气体检测载荷'),
('DJI-M300-RTK', 'v04.00.0000', NULL, NULL, 'ALG-001', NULL, '绝缘子检测算法需 NVIDIA Orin 边缘计算');


-- ============================================================================
-- 附录: 常用查询模板
-- ============================================================================

-- A.1 L1 精确匹配实体
-- SELECT id, name, status, description FROM device WHERE id = ? OR name = ?;

-- A.2 L1 模糊匹配预筛选 (查别名表)
-- SELECT ea.entity_id, ea.alias, ea.alias_type
-- FROM entity_aliases ea
-- WHERE ea.entity_type = 'DEVICE' AND ea.alias LIKE 'M300%';

-- A.3 L1 获取活跃实体列表 (排除退役/维修)
-- SELECT id, name, model FROM device WHERE status = 'active';

-- A.4 L2 设备-航线航程校验
-- SELECT d.id AS device_id, d.max_range_m, d.rth_margin_percent,
--        r.id AS route_id, r.total_distance_m,
--        CASE WHEN d.max_range_m >= r.total_distance_m * (1 + d.rth_margin_percent / 100.0)
--             THEN 1 ELSE 0 END AS range_ok
-- FROM device d CROSS JOIN route r
-- WHERE d.id = 'UAV-001' AND r.id = 'ROUTE-R3';

-- A.5 L2 设备-载荷重量校验
-- SELECT d.id, d.max_payload_kg, p.id, p.weight_kg,
--        CASE WHEN p.weight_kg <= d.max_payload_kg THEN 1 ELSE 0 END AS weight_ok
-- FROM device d CROSS JOIN payload p
-- WHERE d.id = ? AND p.id IN (SELECT target_entity_id FROM entity_relationships
--                              WHERE source_entity_id = ? AND relationship_type = 'carries');

-- A.6 L2 飞行计划冲突检测 (同一设备时间重叠)
-- SELECT fp2.* FROM flight_plans fp1
-- JOIN flight_plans fp2 ON fp1.device_id = fp2.device_id AND fp1.plan_id != fp2.plan_id
-- WHERE fp1.plan_id = ?
--   AND fp2.status IN ('planned', 'approved', 'active')
--   AND fp1.scheduled_start < fp2.scheduled_end
--   AND fp1.scheduled_end > fp2.scheduled_start;

-- A.7 审计统计: 按判决类型统计
-- SELECT verdict, COUNT(*) AS cnt,
--        AVG(overall_confidence) AS avg_conf,
--        AVG(total_duration_ms) AS avg_duration_ms
-- FROM audit_log
-- WHERE timestamp_iso8601 >= datetime('now', '-7 days')
-- GROUP BY verdict
-- ORDER BY cnt DESC;

-- A.8 审计统计: 按规则 ID 统计失败率
-- SELECT rule_id, COUNT(*) AS total_evaluations,
--        SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END) AS passed_count
-- FROM ... -- 需要从 audit_log.rule_traces_json 解析 (MVP 阶段在 Python 层做)

-- A.9 实体完整性检查: 列出所有缺失关联的实体
-- 设备未指定常驻起降点
-- SELECT id, name FROM device WHERE home_airport_id IS NULL;
-- 航线未关联巡检区域
-- SELECT id, name FROM route WHERE mission_zone_id IS NULL;
