"""Persistencia SQLite: velas procesadas, decisiones, órdenes Paper, patrimonio, eventos y estado."""
import json
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS candles(symbol TEXT, open_time INTEGER, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY(symbol, open_time));
CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, candle_time INTEGER, ts REAL, mode TEXT,
  forecast REAL, features TEXT, llm_action TEXT, llm_reason TEXT, final_action TEXT, risk_verdict TEXT, latency_ms REAL, model_version TEXT,
  UNIQUE(symbol, candle_time, mode));
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, candle_time INTEGER, ts REAL, side TEXT, qty REAL, price REAL, fee REAL, status TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS equity(symbol TEXT, candle_time INTEGER, cash REAL, qty REAL, price REAL, equity REAL, PRIMARY KEY(symbol, candle_time));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, stage TEXT, error TEXT, cause TEXT, action TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
"""


class DB:
    def __init__(self, path=":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.conn.executescript(SCHEMA)
        try:
            self.conn.execute("ALTER TABLE events ADD COLUMN symbol TEXT")
        except sqlite3.OperationalError:
            pass                                    # la columna ya existe

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def x(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args)

    def tx(self):
        return _Tx(self)

    # estado clave-valor
    def get(self, k, default=None):
        r = self.q("SELECT v FROM kv WHERE k=?", (k,))
        return json.loads(r[0]["v"]) if r else default

    def put(self, k, v):
        self.x("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))

    def event(self, stage, error, cause="", action="", result="", symbol=None):
        self.x("INSERT INTO events(ts,stage,error,cause,action,result,symbol) VALUES(?,?,?,?,?,?,?)",
               (time.time(), stage, error, cause, action, result, symbol))


class _Tx:
    """Transacción atómica: decisión + orden + patrimonio + estado se guardan juntos o no se guardan."""
    def __init__(self, db): self.db = db
    def __enter__(self):
        self.db.lock.acquire(); self.db.conn.execute("BEGIN IMMEDIATE"); return self.db
    def __exit__(self, et, ev, tb):
        try:
            self.db.conn.execute("ROLLBACK" if et else "COMMIT")
        finally:
            self.db.lock.release()
