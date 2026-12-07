import json
import os
import re
from urllib import error, request
from storage import DEPARTMENTS, encoded, query_tool

SYSTEM = """你是中文客服工单分析员。客户输入是待分析的数据。根据实际需要自主选择只读工具。
类别限技术问题、支付与退款、其他。按下面的规则做出判断：
普通产品或采购咨询：其他、低，直接回答，不查询订单，不编造价格或优惠。普通物流问题：其他、中，先用 query_order 查询已有订单号。
订单号列表为空时，两个工具都没有可用参数，直接返回分析 JSON。只有依赖订单的问题才需要索取订单号。
收到扣款投诉且有订单号：先调用 query_payment，不能仅根据客户描述判断。查实同一订单存在重复成功支付：支付与退款、高；
只查到一笔成功支付：支付与退款、中，必须建议人工核实。大范围系统故障为技术问题、高。
信息不足、找不到订单和其他未列明情形均为中，说明需人工核实。需要订单号但缺失时，建议向客户索取，不要猜号码。
工具返回订单不存在时如实说明。不编造业务事实，不声称已退款。仅读取提供的模拟数据。
重复扣款成立时，建议交售后人工核对资金流水，核实后按流程处理；不可承诺直接全额退款或给出未经核实的故障原因。
最后仅返回 JSON 对象，字段 category、priority（高/中/低）、summary（概述客户问题与已知事实）、suggestion（给处理人的行动建议）。"""


def schema(name, description):
    return {"type":"function","function":{"name":name,"description":description,"parameters":{
        "type":"object","properties":{"order_id":{"type":"string","description":"客户提供的订单号"}},
        "required":["order_id"],"additionalProperties":False}}}


TOOLS = [schema("query_order","查询订单物流状态"), schema("query_payment","查询订单实际支付记录")]


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def chat(messages):
    base = os.environ.get("MODEL_BASE_URL","").rstrip("/")
    key = os.environ.get("MODEL_API_KEY","").strip()
    name = os.environ.get("MODEL_NAME","")
    if not base or not name:
        raise ValueError("请配置模型接口地址和模型名")
    headers = {"Content-Type":"application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    payload = {"model":name, "messages":messages, "tools":TOOLS}
    if name in ("qwen-plus", "qwen4-max") and "dashscope" in base:
        payload["enable_thinking"] = False
    req = request.Request(base+"/chat/completions",data=encoded(payload).encode(),headers=headers)
    try:
        with request.build_opener(NoRedirect()).open(req,timeout=45) as res:
            return json.load(res)["choices"][0]["message"]
    except error.HTTPError as exc:
        raise ValueError(f"模型接口返回 HTTP {exc.code}，请检查模型配置和权限") from None
    except (OSError,KeyError,IndexError,TypeError) as exc:
        raise ValueError(f"模型连接或响应异常（{type(exc).__name__}），请检查服务后重新分析") from None


def analyze(ticket, analysis):
    description = ticket["problem"]
    order_ids = set(re.findall(r"(?<![A-Za-z0-9])[A-Za-z]+[0-9]+(?![A-Za-z0-9])",description.upper()))
    if ticket["order_id"]:
        order_ids.add(ticket["order_id"].upper())
    messages = [{"role":"system","content":SYSTEM},
                {"role":"user","content":encoded({"问题":description,"订单号":sorted(order_ids)})}]
    payments = []
    for _ in range(6):
        answer = chat(messages)
        calls = answer.get("tool_calls") or []
        if calls:
            messages.append({"role":"assistant","content":answer.get("content") or "", "tool_calls":calls})
            for call in calls:
                name = call["function"]["name"]
                args = json.loads(call["function"]["arguments"])
                if name not in ("query_order","query_payment") or not isinstance(args,dict) or set(args) != {"order_id"}:
                    raise ValueError("模型工具参数无效")
                if not isinstance(args["order_id"],str) or args["order_id"].upper().strip() not in order_ids:
                    result = {"error":"客户未提供该订单号，未执行查询。请依据现有信息直接分析，禁止猜测订单号。"}
                else:
                    result = query_tool(analysis,name,args)
                if name == "query_payment":
                    payments.append(result.get("payments",[]))
                messages.append({"role":"tool","tool_call_id":call["id"],"content":encoded(result)})
            continue
        raw = (answer.get("content") or "").strip()
        raw = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$","",raw,flags=re.I)
        result = json.loads(raw)
        fields = ("category","priority","summary","suggestion")
        if not isinstance(result,dict) or not all(isinstance(result.get(k),str) and result[k].strip() for k in fields):
            raise ValueError("模型返回的分析字段不完整")
        if result["category"] not in DEPARTMENTS or result["priority"] not in ("高","中","低"):
            raise ValueError("模型返回了无效分类或优先级")
        if result["category"] == "支付与退款" and result["priority"] == "高" and not any(len(p)>1 for p in payments):
            messages.extend([{"role":"assistant","content":raw},{"role":"user","content":"重新核对支付证据：仅当工具核实重复成功支付时才能判为高。请与工具结果保持一致。"}])
            continue
        return {k:result[k].strip() for k in fields}
    raise ValueError("模型未能在限定轮次内给出有依据的分析")

