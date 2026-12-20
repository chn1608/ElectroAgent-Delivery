"""Exercised through the same HTTP entry points as the browser, without model credentials."""
from argparse import ArgumentParser
from http.server import ThreadingHTTPServer
from functools import partial
import json
from pathlib import Path
import math
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic,sleep
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import unittest

from electroagent.server import App,Handler,ROOT

def field(key,value):
    return lambda result: result[key]==value
def near(value):
    return lambda result: math.isclose(result["value"],value,rel_tol=1e-8,abs_tol=1e-10)
def item(key,value):
    return lambda data:any(d[key]==value for d in data)

CASES=[
 ("计算","10V 加在 5kΩ 上，按欧姆定律电流是多少？","calculate",near(0.002),"2 mA"),
 ("计算","电阻 2kΩ 流过 3mA，求两端电压。","calculate",near(6),"6 V"),
 ("计算","15V 与 20mA 的直流功率求多少？","calculate",near(.3),"0.3 W"),
 ("计算","2kΩ、3kΩ、5kΩ 串联的总阻值是多少？","calculate",near(10000),"10 kΩ"),
 ("计算","6kΩ 和 3kΩ 并联求等效电阻。","calculate",near(2000),"2 kΩ"),
 ("计算","输入 12V，上臂 10kΩ，下臂 20kΩ，求分压输出。","calculate",near(8),"8 V"),
 ("计算","总电流 6mA，两支路为 1kΩ 与 2kΩ，第一支路分流多少？","calculate",near(.004),"4 mA"),
 ("计算","4.7kΩ 和 220nF 组成 RC，求时间常数。","calculate",near(.001034),"1.034 ms"),
 ("计算","15kΩ 和 47nF 的 RC 截止频率？","calculate",near(1/(2*math.pi*15000*47e-9)),"约 225.752 Hz"),
 ("计算","反相放大，输入 2kΩ，反馈 22kΩ，理论放大倍数？","calculate",near(-11),"−11 V/V"),
 ("计算","同相运放下臂 5kΩ，反馈 15kΩ，计算闭环增益。","calculate",near(4),"4 V/V"),
 ("知识","查 STM32F103C8 官方资料，PA9 和 PA10 对应什么？","knowledge",item("id","KB-01"),"包含 ST 官方卡片"),
 ("知识","比较 LM358 与 LM358B 的典型 GBW。","knowledge",lambda x:{"KB-02","KB-03"}<=set(e["id"] for e in x),"两个器件均有来源"),
 ("知识","查询 1N4148 反向恢复和反向电压额定值。","knowledge",item("id","KB-04"),"包含 Nexperia 卡片"),
 ("知识","I²C 的 SDA 和 SCL 为什么要上拉？","knowledge",item("id","KB-06"),"包含 NXP 卡片"),
 ("知识","运放输出饱和削顶，要检查哪些条件？","knowledge",item("id","KB-07"),"包含饱和故障排查"),
 ("知识","解释 RC 充放电初始条件和阶跃响应。","knowledge",item("id","KB-08"),"包含 RC 阶跃卡片"),
 ("知识","低通和高通滤波的电容位置有什么差别？","knowledge",item("id","KB-05"),"包含 RC 拓扑"),
 ("知识","查询无对应资料 ZXY38982。","knowledge",lambda x:x==[],"明确无匹配"),
 ("电路","创建 10kΩ、100nF、1kHz 的 RC 低通电路。","circuit_build",field("kind","lowpass"),"创建低通拓扑"),
 ("电路","把当前电路电阻改成 20kΩ。","circuit_build",lambda x:math.isclose(x["theory"]["cutoff_hz"],79.5774715459),"以同会话前一步为上下文"),
 ("电路","读取当前画布结构，告诉我有几个节点。","circuit_read",lambda x:x["summary"]["node_count"]>=3,"数据包含实际节点"),
 ("电路","搭建 RC 高通，电阻 2kΩ 电容 330nF。","circuit_build",field("kind","highpass"),"创建高通拓扑"),
 ("电路","创建 2.2kΩ、100uF、5V 的 RC 充电电路。","circuit_build",lambda x:x["kind"]=="step" and math.isclose(x["theory"]["at_tau_v"],3.1606027941427883),"阶跃参数与 63.2% 读数"),
 ("电路","搭建 9V 输入、3kΩ 和 6kΩ 的分压电路。","circuit_build",lambda x:x["theory"]["output_v"]==6,"输出 6 V"),
 ("电路","创建 2kΩ 和 3kΩ 的串联实验。","circuit_build",lambda x:x["theory"]["eq_ohm"]==5000,"串联 5 kΩ"),
 ("电路","创建 2kΩ 和 2kΩ 的并联实验。","circuit_build",lambda x:x["theory"]["eq_ohm"]==1000,"并联 1 kΩ"),
 ("电路","生成 6V、400Hz 半波整流电路，负载 1kΩ。","circuit_build",lambda x:any(e["code"]=="d" for e in x["summary"]["elements"]),"明确存在二极管"),
 ("电路","搭建反相运放，输入电阻 1kΩ，反馈电阻 5kΩ。","circuit_build",lambda x:x["theory"]["gain"]==-5,"理想增益 −5"),
 ("文件","列出工作区文件列表。","list_files",lambda x:"stm32/main.c" in x,"可发现样例"),
 ("文件","读取 `stm32/main.c` 第 1–4 行。","read_file",lambda x:x["first"]==1 and "RCC_APB2ENR" in x["content"],"按行读取"),
 ("文件","搜索工作区内容“GPIOC_BSRR”。","search_files",lambda x:any(i["path"]=="stm32/main.c" and i["line"] for i in x),"出处可定位"),
 ("文件","新建 `notes-lab.txt` 并写入“原始内容”。","edit_file",lambda x:"+原始内容" in x["diff"],"写入与差异记录"),
 ("文件","把 `notes-lab.txt` 中“原始内容”替换成“优化内容”。","edit_file",lambda x:bool(x["previous_sha256"]) and "+优化内容" in x["diff"],"替换及备份摘要"),
 ("文件","复制 `notes-lab.txt` 到 `notes-copy.txt`。","transfer_file",field("destination","notes-copy.txt"),"实际复制"),
 ("文件","重命名 `notes-copy.txt` 为 `notes-rename.txt`。","transfer_file",lambda x:x["move"] and x["destination"]=="notes-rename.txt","实际重命名"),
 ("嵌入式","分析 `stm32/ElectroLab.uvprojx` 的 MCU 型号和 Target。","keil_analyze",lambda x:x["targets"][0]["mcu"]=="STM32F103C8","MCU 与 Target 来源于 XML"),
 ("嵌入式","分析 Keil 工程初始化流程和 GPIO 证据。","keil_analyze",lambda x:x["init_calls"][0]["call"]=="MX_GPIO_Init" and len(x["pins"])==6,"源码函数与 IOC 六项引脚"),
 ("嵌入式","输出 Keil 工程审查报告到 `generated/review.md`。","keil_report",lambda x:"初始化调用" in x["diff"],"保存 Markdown 审查报告"),
 ("嵌入式","检查软硬件接口一致性，映射为 `stm32/hardware.json`。","interface_check",lambda x:all(i["verdict"]=="一致" for i in x["rows"]),"六项在给定约束下匹配"),
 ("嵌入式","定位软硬件对接冲突，使用 `stm32/hardware_conflict.json`。","interface_check",lambda x:sum(i["verdict"]=="冲突" for i in x["rows"])==2,"UART、ADC 冲突且缺证据项待确认"),
 ("异常","读取 `../private.txt`。","read_file",None,"工作区外路径被拒绝"),
 ("异常","1V 加在 0Ω 上，按欧姆定律求电流。","calculate",None,"拒绝除零"),
 ("异常","读取 `stm32/main.c` 第 20–2 行。","read_file",None,"拒绝倒置行区间"),
 ("异常","新建 `forbidden.txt` 并写入“拒绝后不落盘”。","edit_file",None,"拒绝审批后无文件"),
 ("异常","电压表测量当前画布真实读数。","circuit_measurement",None,"没有浏览器样本时给出错误"),
 ("异常","完成 Keil 重建 Target Absent。","keil_build",None,"审批通过后仍拒绝不存在的 Target"),
]

def fetch(port,path,body=None,token=""):
    req=Request(f"http://127.0.0.1:{port}{path}",data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None,
                headers={"Content-Type":"application/json","X-Local-Token":token})
    with urlopen(req,timeout=10) as res:
        return json.load(res)

def run_cases(folder):
    workspace=folder/"sample"
    shutil.copytree(ROOT/"examples"/"stm32",workspace/"stm32",ignore=shutil.ignore_patterns("Objects","Listings","DebugConfig","*.uvguix.*"))
    app=App(workspace,folder/"data")
    with ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,app=app)) as http:
        Thread(target=http.serve_forever,daemon=True).start()
        port=http.server_port
        token=fetch(port,"/api/bootstrap")["token"]
        results=[]
        try:
            for i,(category,prompt,tool,check,expected) in enumerate(CASES,1):
                start=monotonic()
                tid=fetch(port,"/api/task",{"session":"acceptance","prompt":prompt,"mode":"local"},token)["id"]
                event=None
                verdict=None
                for _ in range(700):
                    row=fetch(port,"/api/task?id="+tid)
                    if row["status"]=="approval":
                        a=[e for e in row["events"] if e["kind"]=="approval"][-1]["data"]
                        if verdict!=a["approval_id"]:
                            fetch(port,"/api/approval",{"id":tid,"approval_id":a["approval_id"],"allow":"forbidden.txt" not in prompt},token)
                            verdict=a["approval_id"]
                    if row["status"] not in {"running","queued","approval"}:
                        break
                    sleep(.025)
                selected=[e["data"] for e in row["events"] if e["kind"]=="tool_result" and e["data"]["tool"]==tool]
                event=selected[-1] if selected else {}
                ok=(event.get("ok") is False and ("forbidden.txt" not in prompt or not (workspace/"forbidden.txt").exists())) if check is None else (
                    event.get("ok") is True and bool(check(event.get("result"))))
                results.append({"id":f"EA-{i:02d}","category":category,"input":prompt,"expected":expected,
                                "expected_tool":tool,"status":"通过" if ok else "失败","human":"待课程参与者复核",
                                "elapsed_ms":round(1000*(monotonic()-start),2),"task":row})
            return results
        finally:
            http.shutdown()
            app.agent.pool.shutdown()

def main():
    parser=ArgumentParser()
    parser.add_argument("--output-dir",type=Path,default=ROOT/".local/test-results")
    output=parser.parse_args().output_dir
    output.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix="electroagent-") as temp:
        results=run_cases(Path(temp))
    (output/"acceptance.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf8")
    lines=["# 课程验收问题与实测输出","","模式统一为本地规则代理。人工评价待课程参与者复核。所有原始工具事件保存在 acceptance.json。",""]
    for x in results:
        task=x["task"]
        events=[e["data"] for e in task["events"] if e["kind"]=="tool_result"]
        toolchain=" → ".join(e["tool"] for e in events) or "未执行"
        lines += [f'## {x["id"]} {x["category"]} · {x["status"]}',"",
                  f'- 输入　{x["input"]}',f'- 预期　{x["expected"]}',f'- 工具链　{toolchain}',
                  f'- 耗时　{x["elapsed_ms"]:.2f} ms',f'- 人工评价　{x["human"]}',"",
                  "实际输出","",task["answer"][:6000],""]
    (output/"TEST_REPORT.md").write_text("\n".join(lines),encoding="utf8")
    print(f'{sum(x["status"]=="通过" for x in results)}/{len(results)}')
    for x in results:
        if x["status"]=="失败":
            print(x["id"],x["expected_tool"],x["task"]["answer"][:500])
    return int(any(x["status"]=="失败" for x in results))
if __name__=="__main__":
    raise SystemExit(main())
