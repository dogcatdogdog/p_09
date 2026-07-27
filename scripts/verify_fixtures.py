"""Quick verification that conftest fixtures work."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Test 1: fixture loading
from tests.conftest import _load_json_fixture
data = _load_json_fixture("pass_normal.json")
print(f"Sample loaded: {data.get('request_id', 'N/A')}")
print("Fixture loading: OK")

# Test 2: db fixture (manually exercise)
from tests.conftest import db
gen = db()
conn = next(gen)
try:
    cur = conn.execute("SELECT COUNT(*) AS cnt FROM device")
    device_count = cur.fetchone()["cnt"]
    print(f"Devices in seed DB: {device_count}")

    cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = [row["name"] for row in cur.fetchall()]
    print(f"Tables ({len(tables)}): {', '.join(tables[:5])}...")
    print("db fixture: OK")
finally:
    # Teardown
    try:
        next(gen)
    except StopIteration:
        pass

print("\nAll verifications passed!")
