import json
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path

class Queue:
    def __init__(self, filename):
        self.filename = Path(filename)
        self.filename.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY, status TEXT NOT NULL, stage TEXT NOT NULL,
                progress INTEGER NOT NULL, payload TEXT NOT NULL, result TEXT,
                error TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.filename, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def submit(self, payload):
        task_id = uuid.uuid4().hex
        with self.connect() as db:
            db.execute("INSERT INTO tasks(id,status,stage,progress,payload) VALUES(?,?,?,?,?)",
                       (task_id, "pending", "queued", 0, json.dumps(payload, ensure_ascii=False)))
        return task_id

    def recover(self):
        with self.connect() as db:
            return db.execute("UPDATE tasks SET status='pending',stage='queued',progress=0 WHERE status='running'").rowcount

    def claim(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM tasks WHERE status='pending' ORDER BY created_at,id LIMIT 1").fetchone()
            if row is None:
                return None
            db.execute("UPDATE tasks SET status='running',stage='preparing',progress=5 WHERE id=?", (row["id"],))
            return row["id"], json.loads(row["payload"])

    def update(self, task_id, stage, progress):
        with self.connect() as db:
            db.execute("UPDATE tasks SET stage=?, progress=? WHERE id=? AND status='running'", (stage, progress, task_id))

    def finish(self, task_id, result):
        with self.connect() as db:
            db.execute("UPDATE tasks SET status='done',stage='complete',progress=100,result=? WHERE id=?",
                       (json.dumps(result, ensure_ascii=False), task_id))

    def fail(self, task_id, error):
        with self.connect() as db:
            db.execute("UPDATE tasks SET status='failed',stage='failed',error=? WHERE id=?", (error[:500], task_id))

    def get(self, task_id):
        with self.connect() as db:
            row = db.execute("SELECT id,status,stage,progress,result,error FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["result"] = json.loads(data["result"]) if data["result"] else None
        return data
