import sqlite3, json, time, uuid, os
from contextlib import contextmanager
def uid(): return uuid.uuid4().hex
def now(): return time.time()
def dump(v): return json.dumps(v,ensure_ascii=False,separators=(',',':'))
def load(v): return json.loads(v)
SCHEMA="""
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, tenant TEXT NOT NULL, owner TEXT NOT NULL,title TEXT NOT NULL,classification TEXT NOT NULL,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY,session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE, role TEXT NOT NULL, body TEXT NOT NULL, citations TEXT NOT NULL DEFAULT '[]',created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS memory(tenant TEXT NOT NULL,owner TEXT NOT NULL,key TEXT NOT NULL,value TEXT NOT NULL,updated REAL NOT NULL,PRIMARY KEY(tenant,owner,key));
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,classification TEXT NOT NULL,version INTEGER NOT NULL,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,owner TEXT NOT NULL,session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,request_key TEXT NOT NULL,request_hash TEXT NOT NULL,kind TEXT NOT NULL,input TEXT NOT NULL,context TEXT NOT NULL,status TEXT NOT NULL,result TEXT,error TEXT,created REAL NOT NULL,updated REAL NOT NULL,deadline REAL NOT NULL,claimed REAL,latency_ms INTEGER, reserved INTEGER NOT NULL DEFAULT 0,actual INTEGER,input_tokens INTEGER,output_tokens INTEGER,UNIQUE(session,request_key));
CREATE TABLE IF NOT EXISTS approvals(id TEXT PRIMARY KEY,job TEXT NOT NULL UNIQUE REFERENCES jobs(id) ON DELETE CASCADE,tenant TEXT NOT NULL,requester TEXT NOT NULL,decision TEXT NOT NULL,reviewer TEXT,created REAL NOT NULL,decided REAL);
CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY,tenant TEXT NOT NULL,owner TEXT NOT NULL,job TEXT NOT NULL UNIQUE,summary TEXT NOT NULL,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS feedback(job TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,tenant TEXT NOT NULL,owner TEXT NOT NULL,rating INTEGER NOT NULL,note TEXT NOT NULL,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS traces(id INTEGER PRIMARY KEY AUTOINCREMENT,tenant TEXT NOT NULL,job TEXT NOT NULL,event TEXT NOT NULL,detail TEXT NOT NULL,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT,tenant TEXT NOT NULL,actor TEXT NOT NULL,event TEXT NOT NULL,object TEXT NOT NULL,created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS ledger(tenant TEXT NOT NULL,day TEXT NOT NULL,amount INTEGER NOT NULL,PRIMARY KEY(tenant,day));
CREATE INDEX IF NOT EXISTS session_owner ON sessions(tenant,owner,created);
CREATE INDEX IF NOT EXISTS job_queue ON jobs(status,created);
CREATE INDEX IF NOT EXISTS message_session ON messages(session,created);
"""
class DB:
    def __init__(self,path):
        self.path=path
        os.makedirs(os.path.dirname(os.path.abspath(path)),exist_ok=True)
        with self.connect() as c:
            c.execute('PRAGMA journal_mode=WAL')
            c.executescript(SCHEMA)
    @contextmanager
    def connect(self,write=False):
        c=sqlite3.connect(self.path,timeout=8,isolation_level=None)
        c.row_factory=sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('PRAGMA busy_timeout=8000')
        try:
            if write: c.execute('BEGIN IMMEDIATE')
            yield c
            if write: c.commit()
        except BaseException:
            if write: c.rollback()
            raise
        finally: c.close()
def audit(c,p,event,obj): c.execute('INSERT INTO audit(tenant,actor,event,object,created) VALUES(?,?,?,?,?)',(p.tenant,p.sub,event,obj,now()))
def trace(c,tenant,j,event,detail=''): c.execute('INSERT INTO traces(tenant,job,event,detail,created) VALUES(?,?,?,?,?)',(tenant,j,event,detail,now()))
