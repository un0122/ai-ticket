import json
import os
from urllib import error, request

import model
from storage import DEPARTMENTS, db, encoded, now


def reserve(c, ticket, retry=False):
    row = c.execute("SELECT * FROM tickets WHERE id=?", (ticket,)).fetchone()
    allowed = ("失败","结果未知") if retry else ("未发送",)
    if row["priority"] != "高" or row["notice"] not in allowed:
        return None
    text = "\n".join([f"紧急工单 {ticket}",row["summary"],f"优先级：{row['priority']}",
                      f"部门：{row['department']}",f"负责人：{row['owner']}"])
    body = encoded({"msg_type":"text","content":{"text":text}})
    c.execute("UPDATE tickets SET notice='发送中' WHERE id=?", (ticket,))
    cur = c.execute("INSERT INTO notices(ticket,created,status,body,detail) VALUES(?,?,'发送中',?,'')",
                    (ticket,now(),body))
    return cur.lastrowid


def transmit(body):
    url = os.environ.get("FEISHU_WEBHOOK_URL","http://mock:9000/webhook")
    req = request.Request(url,data=body.encode(),headers={"Content-Type":"application/json"})
    try:
        with request.build_opener(model.NoRedirect()).open(req, timeout=6) as response:
            data = json.load(response)
        if isinstance(data,dict) and type(data.get("code")) is int:
            if data["code"] == 0:
                return "成功","接收端已确认"
            return "失败",f"接收端业务错误码 {data['code']}"
        return "结果未知","响应缺少确认码，请核对接收记录"
    except error.HTTPError as exc:
        if exc.code in (408,504):
            return "结果未知",f"HTTP {exc.code}，请核对接收记录"
        return "失败",f"接收端返回 HTTP {exc.code}"
    except (OSError,ValueError) as exc:
        return "结果未知",f"未能确认送达（{type(exc).__name__}），请核对接收记录"


def send_notice(attempt):
    with db() as c:
        row = c.execute("SELECT * FROM notices WHERE id=?", (attempt,)).fetchone()
    try:
        status,detail = transmit(row["body"])
    except Exception as exc:
        status,detail = "结果未知",f"发送中断（{type(exc).__name__}），请核对接收记录"
    with db(True) as c:
        c.execute("UPDATE notices SET status=?,detail=? WHERE id=?", (status,detail,attempt))
        c.execute("UPDATE tickets SET notice=? WHERE id=?", (status,row["ticket"]))


def run_analysis(ticket, analysis):
    with db() as c:
        row = c.execute("SELECT * FROM tickets WHERE id=?", (ticket,)).fetchone()
    try:
        result = model.analyze(row,analysis)
        department, default_owner = DEPARTMENTS[result["category"]]
        with db(True) as c:
            c.execute("""UPDATE tickets SET category=?,priority=?,summary=?,suggestion=?,
                      owner=CASE WHEN department=? AND owner<>'' THEN owner ELSE ? END,department=?
                      WHERE id=?""",(result["category"],result["priority"],result["summary"],result["suggestion"],
                                     department,default_owner,department,ticket))
            c.execute("UPDATE analyses SET status='分析完成',result=? WHERE id=?", (encoded(result),analysis))
            attempt = reserve(c,ticket)
    except Exception as exc:
        message = str(exc)[:300] if isinstance(exc, ValueError) else f"模型响应异常（{type(exc).__name__}）"
        with db(True) as c:
            c.execute("UPDATE analyses SET status='分析失败',error=? WHERE id=?", (message,analysis))
        return
    if attempt is not None:
        send_notice(attempt)

