import json
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from storage import db, init, now
from workflow import reserve, run_analysis, send_notice


@asynccontextmanager
async def lifespan(app):
    init()
    yield


api = FastAPI(title="工单台", lifespan=lifespan)
assets = Path(__file__).parent / "static"
api.mount("/static",StaticFiles(directory=assets),name="static")


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True,extra="forbid")


class Email(Input):
    email: str = Field(min_length=3,max_length=254)

    @field_validator("email")
    @classmethod
    def valid_email(cls,email):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email):
            raise ValueError("邮箱格式有误")
        return email.casefold()


class Submission(Email):
    name: str = Field(min_length=1,max_length=80)
    problem: str = Field(min_length=1,max_length=4000)
    order_id: str = Field(default="",max_length=64)
    token: uuid.UUID


class Lookup(Email):
    id: str = Field(min_length=1,max_length=64)


class Changes(Input):
    owner: str = Field(max_length=80)
    state: Literal["待处理","处理中","已解决"]
    reply: str = Field(max_length=4000)


class Retry(Input):
    confirmed: bool = False


@api.get("/")
def portal():
    return FileResponse(assets/"index.html")


@api.get("/admin")
def admin():
    return FileResponse(assets/"admin.html")


def queue(c,ticket,bg):
    a = c.execute("INSERT INTO analyses(ticket,started,status) VALUES(?,?,'分析中')",(ticket,now()))
    bg.add_task(run_analysis,ticket,a.lastrowid)


def require_ticket(c,ticket):
    row = c.execute("SELECT * FROM tickets WHERE id=?",(ticket,)).fetchone()
    if not row:
        raise HTTPException(404,"未找到工单")
    return row


@api.post("/api/tickets",status_code=201)
def submit(value: Submission, bg: BackgroundTasks):
    with db(True) as c:
        existing = c.execute("SELECT * FROM tickets WHERE token=?",(str(value.token),)).fetchone()
        if existing:
            if any(existing[k] != getattr(value,k) for k in ("name","email","problem","order_id")):
                raise HTTPException(409,"提交标识已被使用，请重新提交")
            return {"id":existing["id"]}
        ticket = "TK-"+uuid.uuid4().hex[:16].upper()
        c.execute("INSERT INTO tickets(id,token,name,email,problem,order_id,created) VALUES(?,?,?,?,?,?,?)",
                  (ticket,str(value.token),value.name,value.email,value.problem,value.order_id,now()))
        queue(c,ticket,bg)
    return {"id":ticket}


@api.post("/api/lookup")
def lookup(value: Lookup):
    with db() as c:
        row = c.execute("SELECT id,created,problem,state,reply FROM tickets WHERE id=? AND email=?",
                        (value.id.upper(),value.email)).fetchone()
    if not row:
        raise HTTPException(404,"工单编号或邮箱不匹配")
    return dict(row)


@api.get("/api/admin/tickets")
def listing():
    with db() as c:
        return [dict(r) for r in c.execute("""SELECT id,name,created,problem,state,priority,department,owner,
                notice,(SELECT status FROM analyses WHERE ticket=t.id ORDER BY id DESC LIMIT 1) AS analysis_status
                FROM tickets t ORDER BY t.rowid DESC""")]


@api.get("/api/admin/tickets/{ticket}")
def detail(ticket: str):
    with db() as c:
        result = dict(require_ticket(c,ticket))
        result.pop("token")
        result["analyses"] = []
        for r in c.execute("SELECT * FROM analyses WHERE ticket=? ORDER BY id DESC",(ticket,)):
            a = dict(r)
            a["result"] = json.loads(a["result"]) if a["result"] else None
            a["calls"] = [{**dict(x),"args":json.loads(x["args"]),"result":json.loads(x["result"])}
                          for x in c.execute("SELECT * FROM calls WHERE analysis=? ORDER BY id",(a["id"],))]
            result["analyses"].append(a)
        result["notices"] = [dict(r) for r in c.execute("SELECT * FROM notices WHERE ticket=? ORDER BY id DESC",(ticket,))]
    return result


@api.patch("/api/admin/tickets/{ticket}")
def update(ticket: str, value: Changes):
    with db(True) as c:
        require_ticket(c,ticket)
        c.execute("UPDATE tickets SET owner=?,state=?,reply=? WHERE id=?",(value.owner,value.state,value.reply,ticket))
    return {"saved":True}


@api.post("/api/admin/tickets/{ticket}/analyze",status_code=202)
def again(ticket: str, bg: BackgroundTasks):
    with db(True) as c:
        row = require_ticket(c,ticket)
        if row["notice"] == "发送中" or c.execute("SELECT 1 FROM analyses WHERE ticket=? AND status='分析中'",(ticket,)).fetchone():
            raise HTTPException(409,"正在处理，请稍后再试")
        queue(c,ticket,bg)
    return {"queued":True}


@api.post("/api/admin/tickets/{ticket}/notify",status_code=202)
def retry(ticket: str, value: Retry, bg: BackgroundTasks):
    with db(True) as c:
        row = require_ticket(c,ticket)
        if row["notice"] == "结果未知" and not value.confirmed:
            raise HTTPException(409,"请先核对接收记录并确认重新发送")
        if c.execute("SELECT 1 FROM analyses WHERE ticket=? AND status='分析中'",(ticket,)).fetchone():
            raise HTTPException(409,"正在分析，请稍后重试")
        attempt = reserve(c,ticket,retry=True)
        if attempt is None:
            raise HTTPException(409,"此工单无需重试通知")
        bg.add_task(send_notice,attempt)
    return {"queued":True}

