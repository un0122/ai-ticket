"""在独立验收实例运行。会切换 Mock 模式并重建本项目的容器。"""
import json
import os
from pathlib import Path
import subprocess
import time
from urllib import request, error
import uuid

ROOT=Path(__file__).resolve().parents[1]
BASE=os.getenv("TEST_WEB_URL","http://127.0.0.1:8000")
MOCK="http://127.0.0.1:9000"
EMAIL="acceptance@example.test"


def http(path, method="GET", data=None, base=BASE):
    raw=json.dumps(data).encode() if data is not None else None
    req=request.Request(base+path,data=raw,method=method,headers={"Content-Type":"application/json"})
    with request.urlopen(req,timeout=15) as res:
        return json.load(res)


def compose(*args,offline=False):
    env=dict(os.environ)
    if offline:
        env["MODEL_BASE_URL"]="http://127.0.0.1:1/v1"
    subprocess.run(["docker","compose",*args],cwd=ROOT,env=env,check=True)


def ready():
    for _ in range(100):
        try:
            http("/api/admin/tickets")
            http("/messages",base=MOCK)
            return
        except OSError:
            time.sleep(.5)
    raise RuntimeError("容器未就绪")


def new(problem,order_id=""):
    return http("/api/tickets","POST",{"name":"验收客户","email":EMAIL,"problem":problem,
                "order_id":order_id,"token":str(uuid.uuid4())})["id"]


def detail(t):
    return http("/api/admin/tickets/"+t)


def done(t):
    for _ in range(180):
        d=detail(t)
        if d["analyses"][0]["status"]!="分析中" and d["notice"]!="发送中":
            return d
        time.sleep(.6)
    raise TimeoutError(t)


def reanalyze(t):
    http("/api/admin/tickets/"+t+"/analyze","POST",{})
    return done(t)


def messages():
    return http("/messages",base=MOCK)


def mode(value):
    http("/mode","POST",{"mode":value},MOCK)


def check(t,cat,priority,department,tool=None,allow_retry=True):
    def valid(d):
        return (d["analyses"][0]["status"]=="分析完成" and d["priority"]==priority and d["category"]==cat
                and d["department"]==department and (not tool or any(x["name"]==tool for x in d["analyses"][0]["calls"])))
    d=done(t)
    if allow_retry and not valid(d): d=reanalyze(t)
    assert valid(d), (t,d["analyses"][0],d["category"],d["priority"])
    print(t,cat,priority,d["notice"],d["summary"],d["suggestion"],flush=True)
    return d


def main():
    ready()
    mode("ok")
    start=len(messages())
    a=new("批量采购有优惠吗？")
    check(a,"其他","低","客服组")
    assert len(messages())==start
    print("PASS 1 普通咨询",flush=True)

    b=new("订单 A1002 被扣款两次，请核实")
    d=check(b,"支付与退款","高","售后组","query_payment")
    assert d["notice"]=="成功" and len(messages())==start+1
    text=messages()[-1]["content"]["text"]
    assert all(s in text for s in (b,d["summary"],"高","售后组",d["owner"]))
    other=new("A1001 好像被扣了两次钱")
    other_d=check(other,"支付与退款","中","售后组","query_payment")
    assert "核实" in other_d["suggestion"] or "核对" in other_d["suggestion"]
    assert len(messages())==start+1
    print("PASS 2 对照支付记录与消息内容",flush=True)

    try:
        compose("up","-d","web",offline=True)
        ready()
        shipping=new("订单 A1001 什么时候到？")
        assert done(shipping)["analyses"][0]["status"]=="分析失败"
    finally:
        compose("up","-d","web")
        ready()
    reanalyze(shipping)
    check(shipping,"其他","中","客服组","query_order",False)
    assert len(messages())==start+1
    print("PASS 3 模型断线与恢复",flush=True)

    d=reanalyze(b)
    assert d["priority"]=="高" and len(messages())==start+1
    try:
        mode("fail")
        f=new("订单 A1002 被扣款两次")
        d=done(f)
        assert d["notice"]=="失败" and "500" in d["notices"][0]["detail"] and len(messages())==start+1
        mode("ok")
        http("/api/admin/tickets/"+f+"/notify","POST",{})
        assert done(f)["notice"]=="成功" and len(messages())==start+2
        mode("timeout")
        u=new("订单 A1002 被扣款两次")
        assert done(u)["notice"]=="结果未知" and len(messages())==start+3
        time.sleep(31)
        assert detail(u)["notice"]=="结果未知" and len(messages())==start+3
    finally:
        mode("ok")
    print("PASS 4 去重、失败重试、超时已送达且未自动重发",flush=True)

    reply="已核对支付记录，售后组正在跟进。"
    http("/api/admin/tickets/"+b,"PATCH",{"owner":"周青","state":"处理中","reply":reply})
    compose("down")
    compose("up","-d")
    ready()
    saved=detail(b)
    assert saved["owner"]=="周青" and saved["notices"][0]["status"]=="成功" and saved["analyses"][0]["calls"]
    public=http("/api/lookup","POST",{"id":b,"email":EMAIL})
    assert public["reply"]==reply and public["state"]=="处理中" and "priority" not in public
    try:
        http("/api/lookup","POST",{"id":b,"email":"wrong@example.test"})
    except error.HTTPError as exc:
        assert exc.code==404
    else:
        raise AssertionError("错误邮箱竟能查询工单")
    print("PASS 5 Compose 重启持久化、正确邮箱查询与错误邮箱拒绝",flush=True)


if __name__=="__main__":
    main()

