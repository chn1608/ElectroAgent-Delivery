"""End-to-end evidence event checks. No API keys or provider calls."""
from tempfile import TemporaryDirectory
from unittest import TestCase
from time import monotonic,sleep
from electroagent.server import App,ROOT

class EvidenceTests(TestCase):
    def setUp(self):
        t=TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.app=App(ROOT/"examples",t.name)
        self.addCleanup(self.app.agent.pool.shutdown)

    def task(self,prompt,mode="local"):
        tid=self.app.agent.start("evidence",prompt,mode)
        limit=monotonic()+8
        while monotonic()<limit:
            row=self.app.state.task(tid)
            if row["status"]=="approval":
                self.app.agent.decide(tid,next(e["data"]["approval_id"] for e in row["events"] if e["kind"]=="approval"),False)
            if tid not in self.app.agent.running:
                return self.app.state.task(tid)
            sleep(.02)
        self.fail("task timeout")

    def test_presearch_and_citation_check(self):
        def reply(messages,schemas):
            self.assertIn("KB-06",messages[-1]["content"])
            return {"content":"开漏输出依赖上拉〔KB-06〕。〔NO-SOURCE〕"}
        self.app.provider.request=reply
        row=self.task("I²C 的 SDA 和 SCL 为什么要上拉？","model")
        self.assertEqual(row["status"],"complete",row["answer"])
        self.assertIn("未核实 NO-SOURCE",row["answer"])
        self.assertEqual(row["events"][-1]["data"]["cited"],["KB-06"])
        self.assertEqual(row["events"][-1]["data"]["unmatched"],["NO-SOURCE"])
        result=next(e["data"] for e in row["events"] if e["kind"]=="tool_result")
        self.assertTrue(result["executed"])
        self.assertIn("UM10204",next(x["locator"] for x in result["result"] if x["id"]=="KB-06"))

    def test_repeated_calls(self):
        replies=iter([{"role":"assistant","tool_calls":[{"id":str(i),"function":{"name":"calculate",
            "arguments":'{"operation":"power","values":[10,0.002]}'}} for i in range(3)]},{"content":"20 mW"}])
        self.app.provider.request=lambda *a:next(replies)
        row=self.task("计算10V 和 2mA 的功率","model")
        calls=[e["data"] for e in row["events"] if e["kind"]=="tool_result"]
        self.assertEqual([c["call"] for c in calls],[1,2])
        self.assertTrue(any(e["kind"]=="tool_blocked" and not e["data"]["executed"] for e in row["events"]))

    def test_no_receipt(self):
        self.app.provider.request=lambda *a:{"content":"结果"}
        row=self.task("计算电阻 5kΩ 上 10V 的电流","model")
        self.assertIn("待核实",row["answer"])
        self.assertFalse(any(e["kind"]=="tool_result" for e in row["events"]))

    def test_rejection(self):
        row=self.task("新建 forbidden.txt 并写入“拒绝后不落盘”。")
        call=next(e["data"] for e in row["events"] if e["kind"]=="tool_result")
        self.assertFalse(call["executed"])
        self.assertFalse(call["ok"])

    def test_unmatched_query(self):
        row=self.task("查询无对应资料 ZXY38982。")
        self.assertEqual(row["events"][-1]["data"]["result"],[])
        self.assertEqual(row["events"][0]["data"]["expected"],["knowledge"])
