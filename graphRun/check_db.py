import sqlite3
import os
import glob

dbs = glob.glob(os.path.join(os.environ["TEMP"], "graph_out_*.dxdb"))
if dbs:
    db = max(dbs, key=os.path.getctime)
    print("Checking", db)
    conn = sqlite3.connect(db)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [r[0] for r in cursor.fetchall()]
    print("Tables:", tables)
    if "DATA_INDEX" in tables:
        cursor.execute("SELECT COUNT(*) FROM DATA_INDEX")
        print(f"DATA_INDEX has {cursor.fetchone()[0]} rows.")
