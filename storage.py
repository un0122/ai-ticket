import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DEPARTMENTS = {"技术问题": ("技术组", "林澈"), "支付与退款": ("售后组", "沈宁"), "其他": ("客服组", "陈禾")}
STATES = ("待处理", "处理中", "已解决")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def db(write=False):
    conn = sqlite3.connect(os.getenv("DB_PATH", "tickets.db"), timeout=20, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init():
    Path(os.getenv("DB_PATH", "tickets.db")).parent.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS tickets(
          id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL,
          problem TEXT NOT NULL, order_id TEXT NOT NULL, created TEXT NOT NULL,
          state TEXT NOT NULL DEFAULT '待处理', reply TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT '', priority TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '',
          suggestion TEXT NOT NULL DEFAULT '', department TEXT NOT NULL DEFAULT '', owner TEXT NOT NULL DEFAULT '',
          notice TEXT NOT NULL DEFAULT '未发送');
        CREATE TABLE IF NOT EXISTS analyses(
          id INTEGER PRIMARY KEY, ticket TEXT REFERENCES tickets(id), started TEXT, status TEXT, error TEXT DEFAULT '', result TEXT);
        CREATE TABLE IF NOT EXISTS calls(
          id INTEGER PRIMARY KEY, analysis INTEGER REFERENCES analyses(id), name TEXT, args TEXT, result TEXT, created TEXT);
        CREATE TABLE IF NOT EXISTS notices(
          id INTEGER PRIMARY KEY, ticket TEXT REFERENCES tickets(id), created TEXT, status TEXT, detail TEXT, body TEXT);
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, state TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS payments(id TEXT PRIMARY KEY, order_id TEXT REFERENCES orders(id), amount INTEGER);
        """)
    with db(True) as c:
        c.executemany("INSERT OR IGNORE INTO orders VALUES(?,?)", [("A1001","已发货"),("A1002","待发货")])
        c.executemany("INSERT OR IGNORE INTO payments VALUES(?,?,?)",
                      [("P101","A1001",199),("P201","A1002",299),("P202","A1002",299)])
        c.execute("UPDATE analyses SET status='分析失败',error='服务重启中断分析，可重新分析' WHERE status='分析中'")
        c.execute("UPDATE tickets SET notice='结果未知' WHERE notice='发送中'")
        c.execute("UPDATE notices SET status='结果未知',detail='服务重启中断确认，请查收件记录' WHERE status='发送中'")


def encoded(value):
    return json.dumps(value, ensure_ascii=False)


def query_tool(analysis, name, args):
    order = args["order_id"].strip().upper()
    with db(True) as c:
        row = c.execute("SELECT state FROM orders WHERE id=?", (order,)).fetchone()
        if not row:
            result = {"order_id":order, "error":"订单不存在"}
        elif name == "query_order":
            result = {"order_id":order, "state":row["state"]}
        elif name == "query_payment":
            rows = c.execute("SELECT id,amount FROM payments WHERE order_id=? ORDER BY id",(order,))
            result = {"order_id":order, "payments":[{"id":r["id"],"amount_cny":r["amount"],"status":"成功"} for r in rows]}
        else:
            raise ValueError("模型请求了未知工具")
        c.execute("INSERT INTO calls(analysis,name,args,result,created) VALUES(?,?,?,?,?)",
                  (analysis,name,encoded(args),encoded(result),now()))
    return result

