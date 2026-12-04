import json
import sqlite3
import threading
import time
from .config import DB_PATH

_lock = threading.Lock()

def connect():
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection

def init_db():
    with connect() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, status TEXT NOT NULL, operation TEXT NOT NULL, files TEXT NOT NULL, options TEXT NOT NULL, result_name TEXT, result_path TEXT, error TEXT, progress INTEGER DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL, expires REAL NOT NULL)''')
        db.execute('CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status)')
        db.execute('''CREATE TABLE IF NOT EXISTS uploads (id TEXT PRIMARY KEY, name TEXT NOT NULL, size INTEGER NOT NULL, offset INTEGER NOT NULL DEFAULT 0, chunks TEXT NOT NULL DEFAULT '[]', expires REAL NOT NULL, job_id TEXT, submission TEXT)''')
        db.execute('CREATE INDEX IF NOT EXISTS uploads_expires ON uploads(expires)')

def create_job(job_id, operation, files, options, expires, connection=None):
    now = time.time()
    values = (job_id,'queued',operation,json.dumps(files),json.dumps(options),now,now,expires)
    if connection is not None:
        connection.execute('INSERT INTO jobs(id,status,operation,files,options,created,updated,expires) VALUES(?,?,?,?,?,?,?,?)', values)
        return
    with _lock, connect() as db:
        db.execute('INSERT INTO jobs(id,status,operation,files,options,created,updated,expires) VALUES(?,?,?,?,?,?,?,?)', values)

def get_job(job_id):
    with connect() as db:
        row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
    if not row:
        return None
    item = dict(row)
    item['files'] = json.loads(item['files'])
    item['options'] = json.loads(item['options'])
    return item

def update_job(job_id, **fields):
    expected_status = fields.pop('expected_status', None)
    fields['updated'] = time.time()
    with _lock, connect() as db:
        where = 'id=?'
        values = list(fields.values()) + [job_id]
        if expected_status:
            statuses = (expected_status,) if isinstance(expected_status, str) else tuple(expected_status)
            where += ' AND status IN (' + ','.join('?' for _ in statuses) + ')'
            values.extend(statuses)
        cursor = db.execute(f"UPDATE jobs SET {', '.join(f'{key}=?' for key in fields)} WHERE {where}", values)
        return cursor.rowcount == 1
