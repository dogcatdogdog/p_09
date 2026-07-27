"""Verify SQLite KB database."""
import sqlite3, os

db = os.path.join(os.path.dirname(__file__), '..', 'data', 'kb', 'validation.db')
db = os.path.abspath(db)

print(f"DB path: {db}")
print(f"DB exists: {os.path.exists(db)}")
print(f"DB size: {os.path.getsize(db)/1024:.1f} KB")

conn = sqlite3.connect(db)
conn.execute("PRAGMA foreign_keys = ON")

tables = conn.execute(
    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
).fetchall()
print(f"\nTables: {len(tables)}")
for t in tables:
    count = conn.execute(f"SELECT COUNT(*) FROM [{t[0]}]").fetchone()[0]
    print(f"  {t[0]:35s} {count} rows")

# Verify key data
print("\n--- Key Data Checks ---")
print(f"Active devices: {conn.execute('SELECT COUNT(*) FROM device WHERE status=?' , ['active']).fetchone()[0]}")
print(f"Active routes: {conn.execute('SELECT COUNT(*) FROM route WHERE status=?' , ['active']).fetchone()[0]}")
print(f"Active no_fly_zones: {conn.execute('SELECT COUNT(*) FROM no_fly_zones WHERE is_active=1').fetchone()[0]}")
print(f"Active rules: {conn.execute('SELECT COUNT(*) FROM rules WHERE is_active=1').fetchone()[0]}")
print(f"Aliases: {conn.execute('SELECT COUNT(*) FROM entity_aliases').fetchone()[0]}")
print(f"Relationships: {conn.execute('SELECT COUNT(*) FROM entity_relationships').fetchone()[0]}")

# Verify conflict scenarios
print("\n--- Conflict Scenario Verification ---")
d = conn.execute("SELECT id, max_range_m FROM device WHERE id='UAV-008'").fetchone()
r = conn.execute("SELECT id, total_distance_m FROM route WHERE id='ROUTE-R3'").fetchone()
print(f"UAV-008 max_range: {d[1]}m, ROUTE-R3 distance: {r[1]}m")
print(f"Range check (8000 >= 8200*1.25=10250): {d[1] >= r[1]*1.25}")

d = conn.execute("SELECT id, max_payload_kg FROM device WHERE id='UAV-008'").fetchone()
p = conn.execute("SELECT id, weight_kg FROM payload WHERE id='PLD-001'").fetchone()
print(f"UAV-008 max_payload: {d[1]}kg, PLD-001 weight: {p[1]}kg")
print(f"Payload check ({d[1]} >= {p[1]}): {d[1] >= p[1]}")

nfz = conn.execute("SELECT id FROM no_fly_zones WHERE id='NFZ-001'").fetchone()
print(f"NFZ-001 exists: {nfz is not None}")

conn.close()
print("\nDone.")
