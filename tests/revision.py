import unittest
from electroagent import circuit, local
from electroagent.responses import profile

class RevisionTests(unittest.TestCase):
    def test_match(self):
        m=circuit.load_match(12,10000,20000,[3330,6670,13330])
        self.assertAlmostEqual(m["open_v"],8)
        self.assertAlmostEqual(m["thevenin_ohm"],20000/3)
        self.assertAlmostEqual(m["max_w"],0.0024)
        for row in m["rows"]:
            load=row["ohm"]
            branch=1/(1/20000+1/load)
            u=12*branch/(10000+branch)
            self.assertAlmostEqual(row["volts"],u)
            self.assertAlmostEqual(row["watts"],u*u/load)
        self.assertEqual(circuit.load_match(12,20000,10000)["open_v"],4)
        self.assertEqual(profile("上臂与下臂已知，求负载功率"),"calculation")

    def test_limits(self):
        for loads in ([],[0],[-1],[True],[float("nan")],[1]*21):
            with self.assertRaises(ValueError):
                circuit.load_match(1,1,1,loads)
        self.assertIsNone(circuit.load_match(0,1,1)["optimum_ohm"])

    def test_read_generated(self):
        for name in ("eda-netlist-123.net","eda-bom-321.csv"):
            path="generated/"+name
            self.assertEqual(local.plan("读取文件 "+path+" 第 2 到 8 行",{}),
                             [("read_file",dict(path=path,start=2,end=8))])
        self.assertEqual(local.plan("EDA 导出网表和 BOM",{}),[("eda_write",{"action":"export"})])
