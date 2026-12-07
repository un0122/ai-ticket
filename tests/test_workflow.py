import os
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi import BackgroundTasks, HTTPException

import app
import model
from storage import db, init, query_tool
from workflow import reserve, send_notice


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ,DB_PATH=os.path.join(tmp.name,"tickets.db"))
        env.start()
        self.addCleanup(env.stop)
        init()
        self.value = app.Submission(name="小林",email="Lin@example.test",problem="查询订单",token=uuid.uuid4())
        self.id = app.submit(self.value,BackgroundTasks())["id"]
        with db(True) as c:
            c.execute("UPDATE tickets SET priority='高',category='支付与退款',owner='沈宁',department='售后组',summary='核实扣款'")
            c.execute("UPDATE analyses SET status='分析完成'")

    def reserve(self,retry=False):
        with db(True) as c:
            return reserve(c,self.id,retry)

    def attempt(self,status):
        a = self.reserve()
        with patch("workflow.transmit",return_value=(status,"收件检查")):
            send_notice(a)

    def test_success_never_resends(self):
        self.attempt("成功")
        self.assertIsNone(self.reserve())
        self.assertIsNone(self.reserve(True))

    def test_failed_notification_can_retry(self):
        self.attempt("失败")
        self.assertIsNone(self.reserve())
        self.assertIsNotNone(self.reserve(True))

    def test_unknown_needs_manual_confirmation(self):
        self.attempt("结果未知")
        self.assertIsNone(self.reserve())
        with self.assertRaises(HTTPException):
            app.retry(self.id,app.Retry(),BackgroundTasks())
        self.assertTrue(app.retry(self.id,app.Retry(confirmed=True),BackgroundTasks())["queued"])

    def test_concurrent_reservations(self):
        with ThreadPoolExecutor(max_workers=6) as workers:
            attempts = list(workers.map(lambda _:self.reserve(),range(6)))
        self.assertEqual(sum(a is not None for a in attempts),1)

    def test_same_operation_id_is_idempotent(self):
        self.assertEqual(app.submit(self.value,BackgroundTasks())["id"], self.id)
        self.assertNotEqual(app.submit(self.value.model_copy(update={"token":uuid.uuid4()}),BackgroundTasks())["id"],self.id)

    def test_public_view(self):
        args = app.Lookup(id=self.id,email=self.value.email.upper())
        self.assertEqual(set(app.lookup(args)),{"id","problem","state","reply","created"})
        with self.assertRaises(HTTPException):
            app.lookup(args.model_copy(update={"email":"other@example.test"}))

    def test_restart_converts_inflight_to_unknown(self):
        self.reserve()
        init()
        self.assertEqual(app.detail(self.id)["notice"],"结果未知")
        self.assertIsNone(self.reserve())

    def test_missing_order_and_seeded_payments(self):
        a=app.detail(self.id)["analyses"][0]["id"]
        self.assertEqual(query_tool(a,"query_order",{"order_id":"A9999"})["error"],"订单不存在")
        self.assertEqual([p["amount_cny"] for p in query_tool(a,"query_payment",{"order_id":"A1002"})["payments"]],[299,299])

    def test_unprovided_order_is_blocked_and_analysis_can_continue(self):
        call = {"id":"test-call","type":"function","function":{
            "name":"query_order","arguments":'{"order_id":"A1001"}'}}
        answer = {"content":'{"category":"其他","priority":"低","summary":"采购咨询","suggestion":"请确认采购数量"}'}
        ticket = {"problem":"采购有优惠吗？","order_id":""}
        with patch.object(model,"query_tool") as tool, patch.object(
            model,"chat",side_effect=[{"tool_calls":[call]},answer]
        ) as chat:
            result = model.analyze(ticket,1)
        tool.assert_not_called()
        self.assertIn("未执行查询",chat.call_args.args[0][-1]["content"])
        self.assertEqual(result["priority"],"低")

    def test_model_error_keeps_ticket(self):
        with patch.object(model,"analyze",side_effect=ValueError("模型不可达")):
            from workflow import run_analysis
            run_analysis(self.id,app.detail(self.id)["analyses"][0]["id"])
        t=app.detail(self.id)
        self.assertEqual(t["analyses"][0]["status"],"分析失败")
        self.assertEqual(t["problem"],self.value.problem)

