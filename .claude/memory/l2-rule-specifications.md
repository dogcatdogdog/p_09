---
name: l2-rule-specifications
description: L2 约束层 18 条跨实体组合校验规则定义 — MVP 3 条核心规则 + 分阶段实施计划
metadata:
  type: project
---

# L2 约束校验规则规格 V1

## 规则引擎选型

MVP: Python 原生函数 + 装饰器注册（~50 行 RuleRegistry）
演进: 规则 >100 条时迁移到 CEL (cel-python)
不选: JSONLogic (无法动态查KB)、OPA/Rego (过重)、business-rules (前向链模式不匹配)

## 规则总览 (18 条)

### 物理约束 (5)
- H-PHY-001: 航程覆盖航线含RTH裕度 [P0坠机] ✅ MVP
- H-PHY-002: 电池能量满足任务消耗 [P0坠机]
- H-PHY-003: 载荷重量在设备限制内 [P0坠机] ✅ MVP
- H-PHY-004: 航线高度不超设备上限 [P0失控]
- H-PHY-005: 航线高度不超120m AGL [P0违规]

### 空间约束 (4)
- H-SPA-001: 航线不穿越禁飞区 [P0军警/空难] ✅ MVP
- H-SPA-002: 航线在巡检区域范围内 [P1漏检]
- H-SPA-003: 起降点支持该设备型号 [P1起降事故]
- S-SPA-001: BVLOS通信覆盖检查 [P1失控]

### 法规约束 (4)
- H-REG-001: BVLOS航线需BVLOS设备 [P0盲飞]
- H-REG-002: RTK航线需RTK设备 [P1碰撞]
- H-REG-003: 人员持设备型号操作资质 [P1违规]
- S-REG-001: CAAC证书在有效期内 [P1保险失效]

### 资源约束 (5)
- H-RES-001: 载荷-传感器依赖满足 [P1数据无效]
- H-RES-002: 算法-传感器类型匹配 [P1检测错误]
- H-RES-003: 固件兼容载荷和算法 [P1飞控异常]
- H-RES-004: 设备无时间重叠飞行计划 [P1任务冲突]
- S-RES-001: 人员操控数不超限 [P2操作失误]

## 分阶段实施

MVP: H-PHY-001, H-PHY-003, H-SPA-001 (3条)
Phase 1 (+1-2周): + H-PHY-005, H-REG-001, H-REG-003, H-RES-004 (7条)
Phase 2 (+1月): + 剩余11条 (18条)
