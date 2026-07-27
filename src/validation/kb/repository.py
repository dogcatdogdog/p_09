"""KB 数据访问层 — 每张表的 Repository 类。

核心方法:
  EntityRepo:
    - entity_exact_match(entity_type, entity_id) → Entity | None
    - entity_by_id(entity_id) → Entity | None
    - get_entities_by_type(entity_type) → list[Entity]
    - get_entity_aliases(entity_id) → list[str]
    - get_aliases_by_type(entity_type) → dict[str, str]

  AliasRepo:
    - resolve_alias(alias_text, entity_type) → canonical_id | None

  RulesRepo:
    - get_active_rules() → list[Rule]
    - get_rules_by_entity_types(types) → list[Rule]

  AuditRepo:
    - insert_audit_log(audit_entry) → record_id
    - get_audit_logs(request_id) → list[AuditEntry]
"""


class EntityRepo:
    """实体数据仓库。"""
    pass


class AliasRepo:
    """别名数据仓库。"""
    pass


class RulesRepo:
    """规则数据仓库。"""
    pass


class AuditRepo:
    """审计日志数据仓库。"""
    pass
