from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from datetime import datetime
from uuid import uuid4

def timestamp():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")

def encode(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":"))

class State:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.db = self.folder/"state.db"
        with self.connect() as c:
            c.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, session TEXT, prompt TEXT,
                    mode TEXT, status TEXT, created TEXT, answer TEXT);
                CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, task TEXT, ts TEXT,
                    kind TEXT, data TEXT);
                CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
                UPDATE tasks SET status='interrupted',answer='应用重启，已保存此前事件'
                    WHERE status IN ('running','approval','queued');
            """)

    @contextmanager
    def connect(self):
        connection=sqlite3.connect(self.db,timeout=8)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def new(self, session, prompt, mode):
        tid = uuid4().hex
        with self.connect() as c:
            c.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?)",(tid,session,prompt,mode,"queued",timestamp(),""))
        return tid

    def state(self, tid, status, answer=""):
        with self.connect() as c:
            c.execute("UPDATE tasks SET status=?,answer=? WHERE id=?",(status,answer,tid))

    def event(self, tid, kind, data):
        with self.connect() as c:
            c.execute("INSERT INTO events(task,ts,kind,data) VALUES(?,?,?,?)",(tid,timestamp(),kind,encode(data)))

    def task(self, tid):
        with self.connect() as c:
            c.row_factory = sqlite3.Row
            row = c.execute("SELECT * FROM tasks WHERE id=?",(tid,)).fetchone()
            if not row:
                raise ValueError("任务不存在")
            events = c.execute("SELECT id,ts,kind,data FROM events WHERE task=? ORDER BY id",(tid,)).fetchall()
        return dict(row) | {"events":[dict(e)|{"data":json.loads(e["data"])} for e in events]}

    def history(self, session, count=12):
        with self.connect() as c:
            c.row_factory=sqlite3.Row
            rows=c.execute("SELECT id,prompt,mode,status,created,answer FROM tasks WHERE session=? ORDER BY rowid DESC LIMIT ?",(session,count)).fetchall()
        return [dict(row) for row in rows][::-1]

    def get(self,key,default=None):
        with self.connect() as c:
            row=c.execute("SELECT value FROM kv WHERE key=?",(key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self,key,value):
        with self.connect() as c:
            c.execute("INSERT OR REPLACE INTO kv VALUES(?,?)",(key,encode(value)))
