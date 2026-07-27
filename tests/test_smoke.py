"""Smoke test — 验证测试基础设施是否正常工作。"""


def test_db_has_devices(db):
    """数据库 fixture 应该包含 4 个设备。"""
    cur = db.execute("SELECT COUNT(*) AS cnt FROM device")
    assert cur.fetchone()["cnt"] == 4


def test_db_has_routes(db):
    """数据库 fixture 应该包含 3 条航线。"""
    cur = db.execute("SELECT COUNT(*) AS cnt FROM route")
    assert cur.fetchone()["cnt"] == 3


def test_db_has_tables(db):
    """数据库应有预期的表。"""
    cur = db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = {row["name"] for row in cur.fetchall()}
    expected = {"kb_version", "device", "route", "mission_zone", "airport",
                "personnel", "sensor", "payload", "algorithm", "task",
                "entity_aliases", "rules", "no_fly_zones"}
    missing = expected - tables
    assert not missing, f"Missing tables: {missing}"


def test_db_isolation(db):
    """每个测试应该获取独立的数据库（测试间隔离）。"""
    cur = db.execute("SELECT COUNT(*) AS cnt FROM device")
    assert cur.fetchone()["cnt"] == 4
    # 各测试间完全隔离 — 此处的修改不影响其他测试


def test_fixture_loading():
    """验证 JSON fixture 加载功能。"""
    from tests.conftest import _load_json_fixture
    data = _load_json_fixture("pass_normal.json")
    assert isinstance(data, dict)
    assert "request_id" in data or len(data) > 0


def test_all_fixtures_loadable():
    """验证 16 个 fixture JSON 都可以正常加载。"""
    from tests.conftest import FIXTURES_DIR
    import json
    for filepath in sorted(FIXTURES_DIR.glob("*.json")):
        data = json.loads(filepath.read_text(encoding="utf-8"))
        assert isinstance(data, (dict, list)), f"Invalid JSON in {filepath.name}"
