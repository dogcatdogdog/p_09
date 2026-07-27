"""
pytest 全局 Fixtures — 为所有测试提供 SQLite 内存数据库和样本数据。

Usage:
    def test_xxx(db):          # 获取干净的 SQLite 内存数据库
    def test_xxx(sample):      # 加载指定的 JSON fixture
    def test_xxx(db, sample):  # 两者组合
"""

import json
import sqlite3
from pathlib import Path
from typing import Optional

import pytest

# ============================================================================
# 路径常量
# ============================================================================
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_FILE = PROJECT_ROOT / "docs" / "kb-database-schema.sql"
FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures" / "validation_inputs"

# ============================================================================
# Schema 加载（模块级缓存，只读一次）
# ============================================================================
_schema_statements: Optional[list[str]] = None


def _load_schema() -> list[str]:
    """解析 DDL SQL 文件，返回可执行的 CREATE/INSERT 语句列表。

    复用 scripts/init_kb.py 的解析逻辑。
    """
    global _schema_statements
    if _schema_statements is not None:
        return _schema_statements

    sql_text = SCHEMA_FILE.read_text(encoding="utf-8")
    lines = sql_text.split("\n")
    statements = []
    buf = []

    for line in lines:
        stripped = line.strip()
        buf.append(line)
        if stripped.endswith(";"):
            stmt = "\n".join(buf).strip()
            buf = []
            if stmt.endswith(";"):
                stmt = stmt[:-1].strip()
            meaningful_lines = [
                ln for ln in stmt.split("\n")
                if ln.strip() and not ln.strip().startswith("--")
            ]
            if meaningful_lines:
                upper = meaningful_lines[0].strip().upper()
                if upper.startswith(("CREATE ", "INSERT ", "DROP ", "ALTER ")):
                    statements.append(stmt)

    _schema_statements = statements
    return statements


# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture
def db():
    """每个测试获取一个干净的 SQLite 内存数据库（含 19 张表 + 种子数据）。

    测试间完全隔离 — 每个测试独立创建和销毁数据库。
    """
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    statements = _load_schema()
    for stmt in statements:
        try:
            conn.execute(stmt)
        except sqlite3.OperationalError as exc:
            err_msg = str(exc).lower()
            # "already exists" / "duplicate" 是无害的
            if "already exists" in err_msg or "duplicate" in err_msg:
                continue
            raise

    # 确保 kb_version 存在（fallback）
    cur = conn.execute("SELECT COUNT(*) AS cnt FROM kb_version")
    if cur.fetchone()["cnt"] == 0:
        conn.execute(
            "INSERT INTO kb_version (version_tag, description, entity_counts) "
            "VALUES ('kb20260724.1', "
            "'MVP seed data - pytest fixture', "
            "'{\"DEVICE\":4,\"ROUTE\":3,\"MISSION_ZONE\":2,\"AIRPORT\":2,"
            "\"PERSONNEL\":3,\"SENSOR\":2,\"PAYLOAD\":2,\"ALGORITHM\":1,\"TASK\":0}')"
        )
        conn.commit()

    yield conn
    conn.close()


@pytest.fixture
def db_connection_factory():
    """返回一个工厂函数，创建独立的 SQLite 连接（用于跨连接测试）。"""
    def _factory() -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
        statements = _load_schema()
        for stmt in statements:
            try:
                conn.execute(stmt)
            except sqlite3.OperationalError as exc:
                err_msg = str(exc).lower()
                if "already exists" in err_msg or "duplicate" in err_msg:
                    continue
                raise
        return conn

    return _factory


def _load_json_fixture(filename: str) -> dict:
    """从 tests/fixtures/validation_inputs/ 加载 JSON fixture。"""
    filepath = FIXTURES_DIR / filename
    if not filepath.exists():
        raise FileNotFoundError(f"Fixture not found: {filepath}")
    return json.loads(filepath.read_text(encoding="utf-8"))


# -- 按场景命名的 Fixture ------------------------------------------------


@pytest.fixture
def sample_pass_normal():
    """正常通过场景。"""
    return _load_json_fixture("pass_normal.json")


@pytest.fixture
def sample_pass_warning():
    """带警告通过场景。"""
    return _load_json_fixture("pass_warning.json")


@pytest.fixture
def sample_clarify():
    """歧义澄清场景。"""
    return _load_json_fixture("clarify_ambiguous.json")


@pytest.fixture
def sample_escalated():
    """约束违反→升级场景。"""
    return _load_json_fixture("escalated_constraint.json")


@pytest.fixture
def sample_rejected_bad_json():
    """JSON 非法→拒绝场景。"""
    return _load_json_fixture("rejected_bad_json.json")


@pytest.fixture
def sample_rejected_injection():
    """注入检测→拒绝场景。"""
    return _load_json_fixture("rejected_injection.json")


@pytest.fixture
def sample_rejected_notfound():
    """实体不存在→拒绝场景。"""
    return _load_json_fixture("rejected_entity_notfound.json")


@pytest.fixture
def sample_rejected_unavail():
    """实体不可用→拒绝场景。"""
    return _load_json_fixture("rejected_entity_unavail.json")


@pytest.fixture
def sample_rejected_hallucination():
    """虚假实体→拒绝场景。"""
    return _load_json_fixture("rejected_hallucination.json")


@pytest.fixture
def sample_rejected_value_range():
    """值域越界→拒绝场景。"""
    return _load_json_fixture("rejected_value_range.json")


@pytest.fixture
def sample_rejected_range_rth():
    """航程不足→拒绝场景。"""
    return _load_json_fixture("rejected_range_rth.json")


@pytest.fixture
def sample_rejected_payload():
    """载荷超重→拒绝场景。"""
    return _load_json_fixture("rejected_payload_weight.json")


@pytest.fixture
def sample_rejected_nofly():
    """禁飞区冲突→拒绝场景。"""
    return _load_json_fixture("rejected_nofly_zone.json")


@pytest.fixture
def sample_edge_boundary():
    """边界值场景。"""
    return _load_json_fixture("edge_boundary_values.json")


@pytest.fixture
def sample_edge_multi():
    """多实体并行场景。"""
    return _load_json_fixture("edge_multi_entity.json")


# -- 通用 Fixture: 按名称加载任意样本 -----------------------------------


@pytest.fixture
def load_sample():
    """工厂 fixture: 按名称加载任意 JSON fixture。

    Usage:
        def test_xxx(load_sample):
            data = load_sample("pass_normal")
    """
    return _load_json_fixture


# -- 批量 Fixture: 加载全部 16 个样本 -----------------------------------


@pytest.fixture
def all_samples() -> list[dict]:
    """返回所有 16 个 fixture JSON 的列表，供回归测试使用。"""
    samples = []
    for filepath in sorted(FIXTURES_DIR.glob("*.json")):
        samples.append({
            "name": filepath.stem,
            "data": json.loads(filepath.read_text(encoding="utf-8")),
        })
    return samples
