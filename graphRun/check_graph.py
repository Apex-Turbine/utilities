import sqlite3
import os
import json

db = r'E:\Repos\phoenix\testfiles\dxdb\05192026.dxdb'
conn = sqlite3.connect(db)
cursor = conn.cursor()
cursor.execute('SELECT graph_json FROM DS_INDEX LIMIT 1')
row = cursor.fetchone()
if row:
    graph = json.loads(row[0])
    for ds in graph.get('datasources', []):
        for strm in ds.get('settings', {}).get('streams', []):
            dtype = strm.get('dtype', '')
            if 'complex' in dtype or 'point3d' in strm.get('mtype', ''):
                print(f"Stream: {strm.get('name')}, dtype: {dtype}, mtype: {strm.get('mtype')}, typecode: {strm.get('typecode')}")
